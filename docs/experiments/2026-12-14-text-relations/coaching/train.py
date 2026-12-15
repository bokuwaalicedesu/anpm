"""Consume one batch of seven ordinary queued fallbacks, using the native verifier."""
import os
from pathlib import Path
from moc_router_cycle import drain,_save,FOLDER,_read
assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations/coach"
os.environ.update(ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off",ANPM_ROUTER_BATCH_SIZE="7")
result=drain(C)
_save(D/"drain.json",result)
for f in sorted((C/FOLDER/"done").glob("*.json")):
 p=_read(f)
 print(p["prompt"],p["decision"],p["reason"],flush=True)
 _save(D/("decision-"+p["id"][:10]+".json"),p)
