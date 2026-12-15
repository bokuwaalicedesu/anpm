"""Revisit the existing mechanism-facet request through the ordinary durable worker."""
from pathlib import Path
import json,os,sys,time
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[3]/"scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle
if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()): raise SystemExit("Use RAM supervisor.")
os.environ["ANPM_ROUTER_BATCH_SIZE"]="1"
root=ram_admission_store().path
j=root/cycle.FOLDER
key="481f5e5807250577e85b549d7c9d45182b7f91fbe7e356667c911e2d287fabff"
pending=j/"pending"/(key+".json");done=j/"done"/(key+".json")
audit=d/"personal/worker-upgrade.json";r=json.loads(audit.read_bytes())
start=time.monotonic()
while pending.exists() and not done.is_file():
    require_headroom()
    if time.monotonic()-start>600: raise TimeoutError(key)
    batch=cycle.drain(root,force=True)
    if any(w["id"]==key for w in batch.get("failed",[])):
        raise RuntimeError(batch["failed"])
    if batch["decision"] in ("busy","retry","paused"):time.sleep(.5)
row=json.loads(done.read_bytes())
r["recovered_retry"]={k:row.get(k) for k in ("id","decision","reason","facet","teacher_id","created_at","updated_at")}
save_report(audit,r)
print(r["recovered_retry"],flush=True)

