"""Restart ordinary desktop queue handling and observe automatic reviews of prior misses."""
import json
import os
from pathlib import Path
import sys
from time import monotonic,sleep
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from learn import snapshot,wait_for_receipt,cycle,save_report

if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise RuntimeError("Use with-training-ram.py.")
os.environ.update(ANPM_TEACHER_ADAPTER="native",ANPM_NATIVE_URL="http://127.0.0.1:18769")
store=Path.home()/".local/state/anpm/pathways"
policy=cycle._policy(store)
if policy["mode"]!="on":
    raise RuntimeError("Default automatic policy must be on.")
out=HERE/sys.argv[1]
out.mkdir(exist_ok=True)
before=snapshot(store)
source={p.stem:json.loads(p.read_bytes())["review"]["id"] for p in (HERE/"automatic-v1").glob("*Q*.json")}
started=datetime.now(timezone.utc).isoformat()
resume=cycle.resume(store)
journal=store/cycle.FOLDER
results={}
deadline=monotonic()+300
while monotonic()<deadline and len(results)!=len(source):
    for f in (journal/"done").glob("*.json"):
        item=json.loads(f.read_bytes())
        for code,old_id in source.items():
            eligible = (item.get("decision") in ("admitted", "verified") or
                        item.get("review_key") == cycle.SCOPE_REVIEW_VERSION + "/" + old_id)
            if eligible and item.get("review_of")==old_id and (code not in results or item["updated_at"]>results[code]["updated_at"]):
                results[code]=item
                save_report(out/(code+".json"),item)
    sleep(.25)
save_report(out/"report.json",dict(started=started,completed=datetime.now(timezone.utc).isoformat(),
    policy=policy,original_jobs=source,resume=resume,review_ids={k:v["id"] for k,v in results.items()},
    before=before,after=snapshot(store)))
for code,item in results.items():
    print(code,item["decision"],item["reason"],flush=True)
if set(source)!=set(results):
    raise SystemExit("Incomplete re-review; consult durable journal.")
