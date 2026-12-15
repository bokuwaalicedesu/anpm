import json,os,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,confirm_neutral
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
out=HERE/"admissible";out.mkdir(exist_ok=True)
while True:
    for f in sorted((HERE/"neutral").glob("*.json")):
        if (out/f.name).is_file(): continue
        require_headroom();event=json.loads(f.read_bytes());item=job_item(store,event["source"])
        result=confirm_neutral(store,item,event)
        _save(store.path/"count-scope-evidence"/"ordered-count-scope-v1"/(item["teacher_id"]+"-final.json"),result)
        _save(out/f.name,result)
        print(f.stem,[(r["qualified"],r.get("independent_algebra")) for r in result["examples"]],flush=True)
    if (HERE/"neutral-ram.json").is_file() and all((out/f.name).exists() for f in (HERE/"neutral").glob("*.json")):break
    time.sleep(1)
