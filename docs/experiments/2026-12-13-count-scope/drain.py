"""Sequential recovery over the completed acquisition manifest; no new source prompts."""
import json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,enrich_report,refine
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
for f in sorted((HERE/"training").glob("*.json"))+sorted((HERE/"augmentation").glob("*.json")):
    require_headroom()
    out=HERE/"release-evidence"/f.name
    if out.exists(): continue
    event=json.loads(f.read_bytes())
    event=event.get("raw",event)
    item=job_item(store,event["source"])
    enriched=enrich_report(store,item,event)
    result=refine(store,item,enriched)
    _save(out,result)
    _save(store.path/"count-scope-evidence"/"ordered-count-scope-v1"/(item["teacher_id"]+"-final.json"),result)
    print(f.name,[(r["qualified"],r.get("fixed",{})) for r in result["examples"]],flush=True)
