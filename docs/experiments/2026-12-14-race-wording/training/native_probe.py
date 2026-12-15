"""Acquire the versioned native trainer's real structured teacher observations."""
from collect import WORK,D
import os
from moc_ram import RamAdmissions
from moc_event_report_teacher import proposal,folder_for
from moc_router_cycle import _read,_save
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(WORK)
out={}
for f in sorted(D.glob("fallback-*.json")):
    run=_read(f)["request"];item=dict(prompt=run["prompt"],teacher_id=run["native"]["id"])
    try:
        out[f.stem]=proposal(folder_for(store,item),item["prompt"],run["answer"])
    except ValueError as exc:
        out[f.stem]={"withheld":str(exc)}
    print(f.stem,out[f.stem],flush=True)
_save(D/"native-proposals.json",out)
