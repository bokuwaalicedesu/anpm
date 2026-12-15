from pathlib import Path
import os,sys,json,time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_ram_guard import require_headroom
def main():
    if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        raise SystemExit("Run under the project's memory supervisor.")
    from moc_admission import ram_admission_store
    from moc_count_clarification import lookup
    from moc_client import ask_moc
    from moc_conversation import InventoryConversation
    import moc_router_cycle as cycle
    mem=ram_admission_store()
    sources=json.loads((HERE/"frozen.json").read_bytes())[:2]
    out=HERE/"personal";out.mkdir(exist_ok=True)
    jobs=[]
    for case in sources:
        require_headroom()
        path=out/(case["id"]+"-foreground.json")
        if not path.is_file():
            start=time.perf_counter();r=ask_moc(case["prompt"],grounded=True,conversation=InventoryConversation(),admissions_path=mem,save=False)
            save_report(path,dict(id=r["id"],time=r.get("created_at"),route=r["route"],answer=r["answer"],teacher=(r.get("native") or {}).get("id"),
                       feedback=r.get("router_feedback"),ms=(time.perf_counter()-start)*1000))
        row=json.loads(path.read_bytes())
        if row.get("feedback"): jobs.append((case,row["feedback"]["id"]))
    cycle.resume(mem)
    stop=time.monotonic()+1500
    for case,key in jobs:
        path=mem.path/cycle.FOLDER/"done"/(key+".json")
        while not path.is_file():
            if time.monotonic()>stop: raise TimeoutError(key)
            require_headroom();time.sleep(.5)
        r=json.loads(path.read_bytes());print(case["id"],r["decision"],r["reason"],flush=True)
        save_report(out/(case["id"]+"-review.json"),{k:r.get(k) for k in ("id","teacher_id","decision","reason","contract_id","scope_clarification","created_at","updated_at")})
    save_report(out/"status.json",dict(store=str(mem.path),cases=[dict(id=case["id"],learned=lookup(mem,case["prompt"]) is not None) for case in sources]))
if __name__=="__main__":main()

