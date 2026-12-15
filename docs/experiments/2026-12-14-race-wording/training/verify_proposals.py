"""Run the exact automatic source analysis on saved normal fallback jobs."""
import os
from collect import D,WORK
from pilot import acquire,folder_for
from moc_router_cycle import _read,_save
from moc_ram import RamAdmissions
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(WORK)
for f in sorted(D.glob("fallback-*.json")):
    run=_read(f)["request"]
    item=dict(prompt=run["prompt"],teacher_id=run["native"]["id"])
    try:
        a,b=acquire(folder_for(store,item),item["prompt"])
        print(f.stem,b,flush=True)
    except ValueError as exc:
        print(f.stem,exc,flush=True)
