"""Let ordinary desktop startup recover the original #68 receipt; do not call the teacher manually."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from time import sleep,monotonic
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/"scripts"))
import moc_router_cycle as cycle
from inkling import save_report
if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise RuntimeError("Use with-training-ram.py")
os.environ.update(ANPM_TEACHER_ADAPTER="native",ANPM_NATIVE_URL="http://127.0.0.1:18769")
store=Path.home()/".local/state/anpm/pathways"
assert cycle._policy(store)["mode"]=="on"
original=json.loads((here.parent/"batch/row-68.json").read_bytes())["review"]
root=store/cycle.FOLDER
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
original_path=root/"done"/(original["id"]+".json")
prior=digest(original_path)
before={p.name:digest(p) for p in store.glob("*.apm")}
tic=monotonic()
started=datetime.now(timezone.utc).isoformat()
resume=cycle.resume(store)
for _ in range(1200):
    for f in (root/"done").glob("*.json"):
        r=json.loads(f.read_bytes())
        if r.get("review_key")==cycle.EVENT_REVIEW_VERSION+"/"+original["id"]:
            after={p.name:digest(p) for p in store.glob("*.apm")}
            save_report(here/"review.json",r)
            save_report(here/"acquisition.json",dict(resume=resume,started=started,updated=datetime.now(timezone.utc).isoformat(),
                 elapsed_seconds=monotonic()-tic,original_id=original["id"],original_digest_before=prior,
                 original_digest_after=digest(original_path),decision=r["decision"],reason=r["reason"],
                 added=sorted(set(after)-set(before)),changed=sorted(k for k in before if after.get(k)!=before[k])))
            print(r["decision"],r["reason"],r.get("contract"),flush=True)
            raise SystemExit()
    sleep(.25)
raise RuntimeError("Worker did not finish within 300 seconds")
