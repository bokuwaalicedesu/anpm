import json,os,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import job_item,enrich_report
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_ram_guard import require_headroom,LowMemoryError
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
out=HERE/"grounded"
out.mkdir(exist_ok=True)
seen=set()
while True:
    for file in sorted((HERE/"training").glob("*.json")):
        if (out/file.name).is_file() or file in seen:
            continue
        seen.add(file)
        event=json.loads(file.read_bytes())
        require_headroom()
        try:
            result=enrich_report(store,job_item(store,event["source"]),event)
        except LowMemoryError:
            raise
        except Exception as exc:
            print(file.name,type(exc).__name__,str(exc),flush=True)
            continue
        _save(out/file.name,result)
        print(file.name,len(result["examples"]),len(result["calls"]),flush=True)
    if (HERE/"ram.json").is_file():
        break
    time.sleep(2)
