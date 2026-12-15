"""Wake the automatic teaching service and collect the original graph's versioned review."""
from pathlib import Path
from time import monotonic,sleep
import json,os,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle
if os.environ.get("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise RuntimeError("Run under the RAM supervisor")
store=Path(os.environ.get("ANPM_CHECKPOINT_DIR",Path.home()/".local/state/anpm/pathways"))
journal=store/cycle.FOLDER
stamp=journal/(cycle.CHOICE_CLAUSE_VERSION+".json")
started=monotonic()
cycle.resume(store)
while monotonic()-started<300:
    require_headroom()
    if stamp.exists():
        markers=json.loads(stamp.read_text())["work_ids"]
        if len(markers)!=1: raise ValueError(f"Unexpected seed identifiers {markers}")
        done=journal/"done"/(markers[0]+".json")
        if done.exists():
            receipt=json.loads(done.read_text())
            save_report(HERE/"worker.json",receipt)
            print(receipt["decision"],receipt["reason"],"wait",monotonic()-started,flush=True)
            break
    sleep(.4)
else: raise TimeoutError("No terminal review yet.")
