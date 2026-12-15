"""Replay the same public chat entry point the desktop calls; block Inkling during scoring."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_router_cycle import _check_ram, _journal, _read, _save

HERE = Path(__file__).resolve().parent
args = argparse.ArgumentParser()
args.add_argument("phase", choices=["score","ask","wait"])
args.add_argument("out", type=Path)
args.add_argument("--store", type=Path)
opts = args.parse_args()
panel = HERE/"panel.json"
assert sha256(panel.read_bytes()).hexdigest() == (HERE/"panel.sha256").read_text().split()[0]
cases = json.loads(panel.read_text())
store = ram_admission_store(opts.store)
opts.out.mkdir(parents=True, exist_ok=True)
class Unavailable(BaseException):
    pass

if opts.phase == "ask":
    rows = []
    for i, (text, *_rest) in enumerate(cases["discovery"]):
        _check_ram(10)
        r = ask_moc(text, admissions_path=store, grounded=True, save=False, conversation=InventoryConversation(),
                    general_max_tokens=1400)
        _save(opts.out / f"discovery-{i}.json", r)
        rows.append({k:r.get(k) for k in ("prompt","id","native","variant","answer","route","prompt_rows","decode_rows","admission","router_feedback")})
        print(i, r["route"], r["answer"][:90], r.get("router_feedback"), flush=True)
    _save(opts.out/"observations.json",rows)
elif opts.phase == "wait":
    rows = []
    for i, r in enumerate(_read(opts.out/"observations.json")):
        work = r["router_feedback"]["id"]
        path = _journal(store)/"done"/(work+".json")
        deadline = time.monotonic() + 420
        while not path.exists() and time.monotonic() < deadline:
            _check_ram(10)
            time.sleep(.8)
        assert path.is_file(), work
        result=_read(path)
        _save(opts.out / f"qualification-{i}.json", result)
        rows.append({k:result.get(k) for k in ("prompt","request_id","id","decision","reason","rules","generation","probes")})
        print(i,result.get("decision"),result.get("reason"),flush=True)
    _save(opts.out/"learning.json",rows)
else:
    rows=[]
    for group in ("discovery","fresh","controls"):
        for case in cases[group]:
            text, food, kind = (case, None, None) if isinstance(case, str) else case
            start = time.perf_counter()
            try:
                with patch("moc_client.native_control",side_effect=Unavailable()):
                    r=ask_moc(text,admissions_path=store,grounded=True,save=False,conversation=InventoryConversation())
                path=((r.get("food_science") or {}).get("paths") or [[]])[0]
                target=([food, "starch", "simple sugars", "small intestine"] if kind=="DIGESTION" else
                        [food,"calcium","hydroxyapatite","bones"]) if food else []
                terms=([path[0]["start"]]+[e["end"] for e in path]) if path else []
                row=dict(route=r["route"], answer=r["answer"], terms=terms, target=target,
                         passed=bool(food and r["route"]=="moc" and terms==target and
                                     all(t in r["answer"].lower() for t in target)),
                         positions=r["prompt_rows"]+r["decode_rows"],
                         trace=r.get("food_router_feedback"), verified_edges=path)
            except Unavailable:
                row=dict(route="defer",passed=food is None,positions=0, teacher_call_blocked=True)
            row.update(prompt=text,group=group,elapsed_ms=round(1000*(time.perf_counter()-start),4))
            rows.append(row)
    _save(opts.out/"scores.json", rows)
    for group in ("discovery","fresh","controls"):
        subset=[r for r in rows if r["group"]==group]
        print(group,sum(r["passed"] for r in subset),"/",len(subset))
