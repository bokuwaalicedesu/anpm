import json,os,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,refine
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_ram_guard import require_headroom,LowMemoryError
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
out=HERE/"counterexamples";out.mkdir(exist_ok=True)
seen=set()
while True:
    files=sorted((HERE/"grounded").glob("*.json"))+sorted((HERE/"augmentation").glob("*.json"))
    for file in files:
        if (out/file.name).is_file() or file in seen:continue
        seen.add(file)
        event=json.loads(file.read_bytes());event=event.get("grounded",event)
        item=job_item(store,event["source"]);require_headroom()
        try: result=refine(store,item,event)
        except LowMemoryError: raise
        except (ValueError,OSError,RuntimeError) as exc:
            print(file.name,type(exc).__name__,str(exc),flush=True); continue
        _save(out/file.name,result)
        evidence=store.path/"count-scope-evidence"/"ordered-count-scope-v1"
        _save(evidence/(item["teacher_id"]+"-final.json"),result)
        print(file.name,[(r["qualified"],r.get("fixed")) for r in result["examples"]],flush=True)
    if all((HERE/q).is_file() for q in ("grounding-ram.json","augmented-ram.json")):break
    time.sleep(3)
