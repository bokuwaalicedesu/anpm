"""Run the tightened verifier on an unresolved queued case, without a second foreground call."""
import os
from pathlib import Path
from moc_router_cycle import _save,_read
from moc_router_text import teach
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
D=Path(__file__).resolve().parent
S=Path.home()/".cache/anpm/study/2026-12-14-text-relations/coach"
for f in D.glob("decision-*.json"):
    p=_read(f)
    if p["decision"]=="withheld":
        result=teach({**p,"store":str(S)},lambda *args:p["proposed_domain"])
        _save(D/("review-"+p["id"][:10]+".json"),result)
        print(result)
