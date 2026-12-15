"""Replay the three concept lessons and evaluate new artifacts in a new process."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_client import ask_moc, native_control
from moc_goods_apps import context, identifier
from path_native_client import continue_visible_answer

HERE=Path(__file__).resolve().parent
PANEL=HERE/"panel.json"
if sha256(PANEL.read_bytes()).hexdigest()!=(HERE/"panel.sha256").read_text().split()[0]:
    raise SystemExit("The frozen evaluation panel changed")
dataset=json.loads(PANEL.read_bytes())


def save(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(json.dumps(data,indent=2)+"\n")


def step(prompt,store):
    return ask_moc(prompt,admissions_path=store,grounded=True,save=False,general_max_tokens=1600)


def teach(folder,state):
    store=ram_admission_store(state)
    for kind,q in zip(("math","economics","python"),dataset["lessons"],strict=True):
        run=step(q,store)
        save(folder/"lessons"/(kind+".json"),run)
        print(kind,run["route"],run.get("admission",{}).get("decision"),run.get("reason"),flush=True)
        assert run["variant"]=="goods_app",run.get("variant")
        assert run["admission"]["decision"] in ("admitted","hit"),run["admission"]
    save(folder/"lesson-checkpoint.json",dict(components=[
        dict(kind=k,graph_id=identifier(k),checkpoint_file=store._file(bytes.fromhex(identifier(k))).name)
        for k in ("math","economics","python")]))


def grade(path,project):
    rows=[]
    def launch(values):
        return subprocess.run([sys.executable,"-I",str(path),*values],capture_output=True,text=True,timeout=3)
    for values in project["argv"]:
        price,count=map(int,values[:2]);sub=price*count
        rate=int(values[2]) if project["rate_bps"] is None else project["rate_bps"]
        levy=int((Decimal(sub)*Decimal(rate)/Decimal(10000)).quantize(Decimal(1),rounding=ROUND_HALF_UP))
        outputs=dict(subtotal=sub,tax=levy,total=sub+levy)
        want=[f"{label}={outputs[label]}" for label in project["fields"]]
        run=launch(values)
        rows.append(dict(argv=values,kind="values",expected=want,stdout=run.stdout,exit=run.returncode,
                         passed=run.returncode==0 and run.stdout.splitlines()==want))
    base=project["argv"][0]
    for mode in dataset["invalid"]:
        v=base[:-1] if mode=="missing operand" else base+["0"] if mode=="extra operand" else [mode,*base[1:]]
        run=launch(v)
        rows.append(dict(argv=v,kind="invalid",expected="nonzero exit and empty stdout",stdout=run.stdout,
                         exit=run.returncode,passed=run.returncode!=0 and run.stdout==""))
    return rows


def blind(folder,state):
    assert (folder/"lesson-checkpoint.json").is_file()
    store=ram_admission_store(state)
    rows=[]
    with patch("moc_client.native_control", side_effect=AssertionError("Held-out project invoked teacher")):
        for spec in dataset["projects"]:
            q=spec["prompt"];r=step(q,store)
            save(folder/spec["id"]/"anpm.json",r)
            assert r.get("route")=="moc" and r["prompt_rows"]+r["decode_rows"]==0
            trace=r["goods_app"]; artifact=folder/spec["id"]/"assets"/trace["filename"]
            artifact.parent.mkdir(parents=True,exist_ok=True)
            artifact.write_text(trace["source"])
            result=grade(artifact,spec)
            rows.append(dict(project=spec["id"],elapsed_ms=r["elapsed_ms"],roots=trace["roots"],
                             links=trace["links"],positions=0,checks=result))
        save(folder/"grade.json",rows)
    assert all(c["passed"] for r in rows for c in r["checks"])
    print("Projects",len(rows),"checks",sum(len(r["checks"]) for r in rows),flush=True)


def controls(folder,state):
    from moc_goods_apps import bind
    store=ram_admission_store(state)
    rows=[]
    for q in dataset["controls"]:
        r=step(q,store)
        rows.append(dict(prompt=q,route=r["route"],positions=r["prompt_rows"]+r["decode_rows"],
                         admission=r.get("admission"),answer=r["answer"],time_ms=r["elapsed_ms"]))
    save(folder/"controls.json",rows)
    assert all(r["route"]=="inkling" and r["positions"]>0 and r["admission"]["decision"]=="rejected" for r in rows)


def ablate(folder,state):
    # Remove one checkpoint at a time on disposable copies only. Ask normal public harness.
    rows=[]
    with TemporaryDirectory() as td:
        for kind in ("math","economics","python"):
            fresh=Path(td)/kind
            shutil.copytree(state,fresh)
            (fresh/(identifier(kind)+".apm")).unlink()
            s=ram_admission_store(fresh)
            calls=[]
            def spy(q,*args,**kwargs):
                calls.append(q)
                return dict(id="ablation-spy",route="inkling",answer="Teacher required",
                            prompt_rows=1,decode_rows=1,finish_reason="eos",engine_timings={})
            with patch("moc_client.native_control",side_effect=spy):
                r=step(dataset["projects"][0]["prompt"],s)
            rows.append(dict(removed=kind,requests=len(calls),route=r["route"],reason=r["admission"].get("reason"),
                             produced=bool(r.get("goods_app",{}).get("source"))))
    save(folder/"ablation.json",rows)
    assert all(r["requests"]==1 and r["route"]=="inkling" and not r["produced"] for r in rows)


def bypass(folder):
    rows=[]
    for project in dataset["projects"]:
        q=project["prompt"]
        for pass_id in (1,2):
            with continue_visible_answer(q,"\n"):
                r=native_control(q,datetime.now(timezone.utc),general_text=True,max_tokens=1800)
            save(folder/project["id"]/f"inkling-{pass_id}.json",r)
        (folder/project["id"]/"assets"/"inkling-warmed.txt").write_text(r["answer"])
        rows.append(dict(project=project["id"],elapsed_ms=r["elapsed_ms"],positions=r["prompt_rows"]+r["decode_rows"],
                         finish=r["finish_reason"],timing="second only",grade="ungrounded teacher source archived; no unrestricted code execution"))
    save(folder/"bypass.json",rows)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("phase",choices=["teach","blind","controls","ablate","bypass"])
    ap.add_argument("folder",type=Path)
    args=ap.parse_args();folder=args.folder.resolve(); store=folder/"pathways"
    if args.phase=="teach" and (folder/"lesson-checkpoint.json").exists():
        raise SystemExit("Lesson checkpoint already exists; use a fresh directory")
    os.environ.update(ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off")
    if args.phase=="bypass": bypass(folder)
    elif args.phase=="teach": teach(folder,store)
    elif args.phase=="blind": blind(folder,store)
    elif args.phase=="ablate": ablate(folder,store)
    else: controls(folder,store)

if __name__=="__main__":
    main()
