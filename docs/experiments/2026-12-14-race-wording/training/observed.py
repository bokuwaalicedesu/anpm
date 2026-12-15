"""Recheck the original foreground observations under the observed-language publication policy."""
import os, shutil
from collect import D,WORK
from moc_event_report_teacher import VERSION
from moc_router_cycle import enqueue_text,FOLDER,_read
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from pathlib import Path
import subprocess,sys
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
require_headroom()
frozen=WORK.parent/"observed"
base=Path.home()/".local/state/anpm/pathways"
assert not frozen.exists()
shutil.copytree(base,frozen)
os.environ.update(ANPM_ROUTER_TEACHING="manual",ANPM_CHECKPOINT_DIR=str(frozen),ANPM_AUTO_SLEEP="off",ANPM_ROUTER_BATCH_SIZE="6")
seed=WORK.parent/"reviewed"
for p in (seed/VERSION).rglob("*.json"):
    if p.name!="proof.json":
        target=frozen/p.relative_to(seed)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,target)
store=RamAdmissions(frozen)
for f in sorted(D.glob("fallback-*.json")):
    run=_read(f)["request"]
    feed=enqueue_text(store,prompt=run["prompt"],run=run,kick=False)
    rid=feed["id"]
    assert rid==run["router_feedback"]["id"]
    probes=WORK/FOLDER/"probes"/rid
    if probes.is_dir():
        shutil.copytree(probes,frozen/FOLDER/"probes"/rid,dirs_exist_ok=True)
os.execv(sys.executable,[sys.executable,str(D/"train.py"),str(frozen)])
