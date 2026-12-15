"""Capture these six freely worded misses as ordinary foreground requests."""
import os
import shutil
import time
from pathlib import Path
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_router_cycle import _save, _read
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom

D = Path(__file__).resolve().parent
WORK = Path.home()/".cache/anpm/study/2026-12-14-race-wording/candidate"
PREVIOUS = D.parents[1]/"2026-12-14-event-reader-update"/"evaluation"
def main():
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
    require_headroom()
    if not WORK.exists():
        WORK.parent.mkdir(parents=True,exist_ok=True)
        shutil.copytree(Path.home()/".local/state/anpm/pathways", WORK)
    os.environ.update(ANPM_CHECKPOINT_DIR=str(WORK),ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    old={r["id"] for r in _read(PREVIOUS/"after"/"fresh.grades.json")["rows"] if r["group"]=="free" and not r["correct"]}
    assert len(old)==6
    for row in _read(PREVIOUS/"fresh.json"):
        if row["id"] not in old:
            continue
        dest=D/("fallback-"+row["id"]+".json")
        if dest.exists():
            continue
        tick=time.monotonic()
        run=ask_moc(row["prompt"],admissions_path=RamAdmissions(WORK),conversation=InventoryConversation(),grounded=True,save=False)
        _save(dest,dict(request=run,wall_ms=(time.monotonic()-tick)*1000))
        assert run["route"]=="inkling" and run["router_feedback"]["decision"]=="queued",run
        print(row["id"],run["answer"],flush=True)
if __name__=="__main__":
    main()
