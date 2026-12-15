"""Feed only the two previously published panels into the ordinary scope learner."""
import json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,learn
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_router_cycle import _save

assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
old=HERE.parent/"2026-12-13-choice-role-teaching/evaluation"
rows=[r for file in (old/"panel.json",old/"reserve/panel.json") for r in json.loads(file.read_text())["rows"]
      if r["id"][0] in "FRGB"]
# Interleave negative samples and eligible samples; all 24 now belong to development.
rows=sorted(rows,key=lambda r:(int(r["id"][1:]),"FGRB".index(r["id"][0])))
out=HERE/"training"
out.mkdir(exist_ok=True)
for r in rows:
    require_headroom()
    file=out/(r["id"]+".json")
    if file.exists():
        continue
    item=job_item(store,r["prompt"])
    try:
        data=learn(store,item,expand=r["id"][0] in "FR")
    except Exception as exc:
        from moc_ram_guard import LowMemoryError
        if isinstance(exc,LowMemoryError):
            raise
        print(r["id"],type(exc).__name__,str(exc),flush=True)
        continue
    _save(file,data)
    print(r["id"],"source",[(x["qualified"],x["annotation"]["choices"],x["annotation"]["slots"]) for x in data["examples"]],len(data["calls"]),flush=True)
