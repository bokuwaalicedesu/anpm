import json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,confirm_neutral
from moc_router_cycle import _save
from moc_ram import RamAdmissions
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
for f in sorted((HERE/"neutral").glob("*.json")):
    event=json.loads(f.read_bytes())
    if not any(r.get("neutral_check",{}).get("final_answer")=="UNDETERMINED" for r in event["examples"]): continue
    item=job_item(store,event["source"])
    result=confirm_neutral(store,item,event)
    _save(HERE/"admissible"/f.name,result)
    _save(store.path/"count-scope-evidence"/"ordered-count-scope-v1"/(item["teacher_id"]+"-final.json"),result)
    print(f.name,[(r["qualified"],r.get("independent_algebra")) for r in result["examples"]],flush=True)
