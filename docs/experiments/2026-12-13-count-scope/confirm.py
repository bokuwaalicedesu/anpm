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
out=HERE/"confirmed";out.mkdir(exist_ok=True)
seen=set()
while True:
    files=sorted((HERE/"counterexamples").glob("*.json"))
    for file in files:
        if (out/file.name).is_file() or file in seen:continue
        seen.add(file)
        event=json.loads(file.read_bytes())
        if not any(r.get("scope_veto") for r in event["examples"]):
            result=event
        else:
            file2=HERE/"grounded"/file.name
            orig=json.loads((file2 if file2.is_file() else HERE/"augmentation"/file.name).read_bytes()); orig=orig.get("grounded",orig)
            item=job_item(store,orig["source"]);require_headroom()
            try: result=refine(store,item,orig)
            except LowMemoryError: raise
            except (ValueError,OSError,RuntimeError) as exc:
                print(file.name,type(exc).__name__,str(exc),flush=True);continue
        _save(out/file.name,result)
        item=job_item(store,event['source'])
        evidence=store.path/"count-scope-evidence"/"ordered-count-scope-v1"
        _save(evidence/(item["teacher_id"]+"-final.json"),result)
        print(file.name,[(r["qualified"],r.get("fixed")) for r in result["examples"]],flush=True)
    if (HERE/"counterexample-ram.json").is_file():break
    time.sleep(2)
