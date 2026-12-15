"""Run each phase in a fresh process; SOURCE cards are accessible only to the teacher verifier."""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc, native_control
from moc_food_science import ROOTS

HERE = Path(__file__).resolve().parent
ap=argparse.ArgumentParser()
ap.add_argument("phase",choices=["lessons","evaluate","bypass","ablate","bench"])
ap.add_argument("out",type=Path)
ap.add_argument("--store",type=Path)
args=ap.parse_args()
args.out.mkdir(exist_ok=True,parents=True)
store=ram_admission_store(args.store or args.out/"store")
panel=json.loads((HERE/"panel.json").read_bytes())
frozen=(HERE/"panel.sha256").read_text().split()[0]
assert sha256((HERE/"panel.json").read_bytes()).hexdigest()==frozen

class WouldCallTeacher(BaseException):
    pass

def write(name,value):
    (args.out/name).write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n")

def invoke(prompt,local):
    block=patch("moc_client.native_control",side_effect=WouldCallTeacher()) if local else nullcontext()
    started=perf_counter()
    try:
        with block:
            run=ask_moc(prompt,admissions_path=store,grounded=True,save=False,general_max_tokens=1100)
    except WouldCallTeacher:
        return dict(route="teacher required",prompt=prompt,elapsed_ms=(perf_counter()-started)*1000)
    return {k:run.get(k) for k in ("id","prompt","answer","variant","admission","route","prompt_rows","decode_rows",
                                    "elapsed_ms","food_science","foreground_teacher_calls","stages")}

if args.phase=="lessons":
    rows=[]
    for q in json.loads((HERE/"curriculum-prompts.json").read_bytes()):
        row=invoke(q,False)
        rows.append(row)
        write("lessons.json",rows)
        print(q,row["route"],row["admission"]["decision"],row["admission"].get("edges"),flush=True)
    assert all(r["admission"]["decision"]=="admitted" for r in rows)
elif args.phase=="evaluate":
    checks=[]
    for kind in ("positive","controls","extra"):
        for case in panel[kind]:
            key,prompt,*expected=case
            row=invoke(prompt,True)
            food=row.get("food_science") or {}
            if kind=="controls":
                passed=row["route"]=="teacher required"
            else:
                graph=food.get("paths") or []
                answer=row.get("answer","").casefold()
                seq=[answer.find(w) for w in expected]
                rels = (["supplies","digests to","absorbed in"] if expected[1]=="starch" else
                        ["supplies","constituent of","structural mineral in"])
                required = list(zip(expected[:-1],rels,expected[1:]))
                observed = [(e["start"],e["relation"],e["end"]) for e in graph[0]] if graph else []
                passed=(required==observed and row.get("route")=="moc" and row["prompt_rows"]==row["decode_rows"]==0 and
                        not row["foreground_teacher_calls"] and seq==sorted(seq) and seq[0]>=0 and
                        len(graph)==1 and [e["root"] for e in graph[0]]==list(ROOTS)
                        and len({e["claim_id"] for e in graph[0]})==3
                        and all(e["citation"] in food["citations"] for e in graph[0])
                        and not any(x in answer for x in (" cure","guarantee","prevents disease")))
            checks.append(dict(case=key,group=kind,passed=passed,**row))
    mirror=json.loads((HERE/"reverse-panel.json").read_bytes())
    row=invoke(mirror["prompt"],True)
    files=(row.get("food_science") or {}).get("paths",[])
    passed=(row.get("route")=="moc" and sorted(p[0]["start"] for p in files)==sorted(mirror["expected_foods"])
            and all(n in row["answer"].casefold() for n in mirror["expected_relations"])
            and row["prompt_rows"]==row["decode_rows"]==0)
    checks.append(dict(case="r1",group="reverse",passed=passed,**row))
    write("fresh.json",checks)
    for c in checks: print(c["case"],c["passed"],round(c["elapsed_ms"],2),c.get("answer"),flush=True)
    assert all(r["passed"] for r in checks)
elif args.phase=="bench":
    from statistics import median
    from math import ceil
    cases=panel["positive"]
    for q in cases:
        assert invoke(q[1],True)["route"]=="moc"
    walls=[]
    for _ in range(20):
        for q in cases:
            start=perf_counter()
            run=invoke(q[1],True)
            walls.append((perf_counter()-start)*1000)
            assert run["route"]=="moc" and run["prompt_rows"]==run["decode_rows"]==0
    stats=dict(primed=len(cases),samples=len(walls),median_ms=median(walls),
               p95_ms=sorted(walls)[ceil(0.95*len(walls))-1],teacher_positions=0)
    write("bench.json",dict(**stats,raw_ms=walls))
    print(stats)
elif args.phase=="bypass":
    rows=[]
    for case in panel["positive"]:
        for repetition in (1,2):
            stamp=perf_counter()
            r=native_control(case[1],datetime.now(timezone.utc),general_text=True,max_tokens=1000)
            rows.append(dict(case=case[0],repetition=repetition,wall_ms=(perf_counter()-stamp)*1000,
                             engine_timings=r.get("engine_timings"), **{k:r[k] for k in ("id","answer","finish_reason","prompt_rows","decode_rows")}))
            write("bypass.json",rows)
            print(case[0],repetition,rows[-1]["wall_ms"],flush=True)
else:
    import shutil, tempfile
    source=Path(store.path)
    rows=[]
    for root in range(3):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"store"
            shutil.copytree(source,path)
            (path/"food-science-v1"/(str(root)+".bin")).unlink()
            store=ram_admission_store(path)
            for case in panel["positive"]:
                row=invoke(case[1],True)
                rows.append(dict(root=ROOTS[root],case=case[0],route=row["route"]))
    write("ablations.json",rows)
    assert all(r["route"]=="teacher required" for r in rows)
