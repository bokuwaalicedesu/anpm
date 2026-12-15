"""Requalify from the installed teacher receipts to a temporary store under a disconnected namespace."""
from pathlib import Path
import importlib.util, json, os, socket, sys
from unittest.mock import patch
from moc_event_report_teacher import call

here=Path(__file__).resolve().parent
study=Path("docs/experiments/2026-12-14-race-wording").resolve()
spec=importlib.util.spec_from_file_location("study39_rebuild", study/"verification/rebuild.py")
audit=importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
audit.STAMP=here/"receipt-rebuild.json"
used=set()
def cached(folder, name, *args, **kwargs):
    assert (folder/(name+".json")).is_file(), name
    ans=call(folder,name,*args,**kwargs)
    used.add(ans[0])
    return ans
assert socket.if_nameindex()==[(1,"lo")]
with patch("moc_event_report_teacher.call",side_effect=cached),patch("moc_role_teacher.request_teacher",side_effect=AssertionError("offline")):
    audit.exercise("verify",audit.SERIES/"observed")
ids=json.loads((study/"verification/personal.json").read_bytes())
assert json.loads(audit.STAMP.read_bytes())==ids
full=json.loads((study/"training/cost.json").read_bytes())
subset={}
for k,v in full["receipts"].items():
    if v["category"] in ("foreground","domain nomination") or k in used:
        subset[k]=v
assert len({i for i in subset if subset[i]["category"]=="structured teaching"})==len(used)
def total(rows):
    return dict(calls=len(rows),prompt=sum(v["prompt"] for v in rows),decode=sum(v["decode"] for v in rows),
                native_s=round(sum(v["elapsed_ms"] for v in rows)/1000,3))
r={"training_requests_during_replay":0,"subset":total(list(subset.values())),"structured":len(used),"subset_ids":sorted(subset)}
(here/"observed-calls.json").write_text(json.dumps(r,indent=2)+"\n")
print(r["subset"],"structured",len(used))
