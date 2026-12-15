"""Process the four ordinary fallbacks via the normal automatic worker."""
from pathlib import Path
import os,time,sys
from collect import D,WORK
from moc_router_cycle import drain, _read, _save, FOLDER
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
work=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else WORK
os.environ.update(ANPM_ROUTER_TEACHING="manual",ANPM_CHECKPOINT_DIR=str(work),ANPM_AUTO_SLEEP="off",ANPM_ROUTER_BATCH_SIZE="4")
tick=time.monotonic()
done=drain(work)
rows={}
for f in sorted(D.glob("fallback-*.json")):
    feed=_read(f)["request"]["router_feedback"]["id"]
    src=work/FOLDER/"done"/(feed+".json")
    if src.exists():
        row=_read(src)
        print(f.name,row["decision"],row["reason"],flush=True)
        rows[f.stem]=row
elapsed=time.monotonic()-tick
_save(D/(work.name+"-worker.json"),dict(summary=done,rows=rows,wall_seconds=elapsed))
print(done,elapsed,flush=True)
