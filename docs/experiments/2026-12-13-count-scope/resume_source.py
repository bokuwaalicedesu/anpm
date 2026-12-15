import json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,learn,enrich_report,refine
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_router_cycle import _save
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
spec=next(r for r in json.loads((HERE.parent/"2026-12-13-choice-role-teaching/evaluation/reserve/panel.json").read_bytes())["rows"] if r["id"]==sys.argv[1])
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
item=job_item(store,spec["prompt"])
source=learn(store,item,expand=True); _save(HERE/"training"/(spec["id"]+".json"),source)
data=enrich_report(store,item,source);_save(HERE/"grounded"/(spec["id"]+".json"),data)
result=refine(store,item,data)
for directory in ("release-evidence",):
    require_headroom(); _save(HERE/directory/(spec["id"]+".json"),result)
_save(store.path/"count-scope-evidence"/"ordered-count-scope-v1"/(item["teacher_id"]+"-final.json"),result)
