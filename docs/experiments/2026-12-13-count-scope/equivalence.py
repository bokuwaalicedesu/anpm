import json,os,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,equivalent_source
from moc_ram import RamAdmissions
from moc_router_cycle import _save
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
for f in sorted((HERE/"admissible").glob("*.json")):
    event=json.loads(f.read_bytes());rs=event['examples']
    if not any(not r['qualified'] and r['prompt']==event['source'] for r in rs) or not any(r['qualified'] for r in rs): continue
    item=job_item(store,event["source"])
    result=equivalent_source(store,item,event)
    (HERE/'equivalence').mkdir(exist_ok=True)
    _save(HERE/"equivalence"/f.name,result)
    _save(store.path/"count-scope-evidence"/"ordered-count-scope-v1"/(item["teacher_id"]+"-final.json"),result)
    print(f.stem,result["examples"][0].get("equivalent_source"),flush=True)
