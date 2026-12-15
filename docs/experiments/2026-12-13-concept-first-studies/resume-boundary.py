"""Retry a scoped lesson after a verifier revision using only an ordinary benefit question."""
import argparse,json,os,time
from pathlib import Path
from unittest.mock import patch
from moc_client import ask_moc
from moc_admission import ram_admission_store
from moc_router_cycle import _save,_read,_journal,status

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("subject"); p.add_argument("store",type=Path); p.add_argument("out",type=Path)
a=p.parse_args()
base=Path(__file__).resolve().parent
a.out.mkdir(parents=True,exist_ok=False)
choices={}
for panel in ("frozen-boundary","transfer-panel"):
    choices.update(_read(base/(panel+".json")))
cfg=choices[a.subject]
os.environ.update(ANPM_ROUTER_TEACHING="on",ANPM_ROUTER_MAX_WAIT_S="0",ANPM_AUTO_SLEEP="off")
store=ram_admission_store(a.store)
first=ask_moc(cfg["why_capacity"],admissions_path=store,grounded=True,save=False)
_save(a.out/"trigger.json",first)
id=first["capacity_curriculum"].get("id")
if id:
    root=_journal(store)
    end=time.monotonic()+650
    while not (root/'done'/(id+".json")).exists():
        if time.monotonic()>end:raise TimeoutError("Waiting for automatic verification")
        time.sleep(1)
    _save(a.out/"review.json",_read(root/'done'/(id+".json")))
results=[]
with patch.dict(os.environ,ANPM_ROUTER_TEACHING="off"),patch("moc_client.native_control",side_effect=AssertionError("teacher needed")):
    for q in [cfg["why_capacity"], *cfg["novel"]]:
        try:
            resp=ask_moc(q,admissions_path=store,grounded=True,save=False)
            results.append({k:resp.get(k) for k in ("prompt","route","answer","capacity_curriculum","capacity_comparison",
                                                    "elapsed_ms","prompt_rows","decode_rows")})
        except AssertionError:
            results.append(dict(prompt=q,route="defer"))
_save(a.out/"score.json",results)
print([(r["route"],bool(r.get("capacity_curriculum"))) for r in results],flush=True)
