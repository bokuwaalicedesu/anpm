import json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,neutral_grade
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
sources=sorted((HERE/"release-evidence").glob("*.json"))
out=HERE/"neutral";out.mkdir(exist_ok=True)
for f in sources:
    require_headroom();event=json.loads(f.read_bytes());item=job_item(store,event["source"])
    result=neutral_grade(store,item,event)
    _save(out/f.name,result)
    _save(store.path/"count-scope-evidence"/"ordered-count-scope-v1"/(item["teacher_id"]+"-final.json"),result)
    print(f.stem,[(r['qualified'],r.get('neutral_check',{}).get('final_answer')) for r in result['examples']],flush=True)
