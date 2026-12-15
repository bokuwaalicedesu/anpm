"""Replay the published development cases with the teacher disconnected, including native packed indexes."""
from itertools import product
from pathlib import Path
import json,sys,time
from statistics import median
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_count_scope import AUTHORITY,_contract
from moc_context_links import contract_id
from moc_ram import RamAdmissions,Packed
from moc_packed_index import PackedIndex
from moc_repeated_choices import handle
from moc_sleep import candidates,discover,load_roots,pack
from moc_sleep_direct import DirectImage
from moc_router_cycle import _save
from selection import inputs
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
rows,controls,dev,val=inputs()
prompt="Colors may repeat and changing their order changes the code. A puzzle lock has six positions. Fill every position with a peg in one of four colors. How many different codes are possible?"
specs=[(r["label_id"],r["prompt"],r["annotation"]["choices"]**r["annotation"]["slots"]) for r in dev]
specs +=[("composed",prompt,sum(1 for _ in product(range(4),repeat=6)))]
specs +=[("source_pin",next(r["prompt"] for r in dev if r["label_id"]=="F4").replace("two panels","three panels"),None)]
def simple(reader,query):
    run={};ok=handle(query,reader,run,lambda *a:None,lambda *a,**kw:None)
    return int(run["answer"]) if ok else None
def check(reader):
    out={key:simple(reader,q) for key,q,_ in specs}
    return {"results":out,"passed":sum(out[k]==want for k,_,want in specs),"total":len(specs)}
token=TEACHER_BLOCKED.set(True)
try:
    logs=[]
    for key,q,want in specs:
        durations=[]
        for _ in range(5):
            start=time.perf_counter_ns()
            run=ask_moc(q,grounded=True,admissions_path=store,save=False)
            durations.append((time.perf_counter_ns()-start)/1.e6)
        logs.append({"case":key,"answer":run.get("answer"),"route":run.get("route"),"expected":want,
                     "prompt":q,"native_positions":[run.get("prompt_rows"),run.get("decode_rows")],
                     "proof":run.get("router_binding",{}),"milliseconds":durations,"median_ms":median(durations)})
    check_ram=check(store); cpp=check(PackedIndex(store))
    roots=load_roots(store.path);groups=discover(roots)
    images=[]
    for helpers,nested in candidates(groups):
        image=DirectImage(pack(roots,groups,helpers,nested)[0])
        try: images.append({"helpers":helpers,"nested":nested,**check(image)})
        finally:image.close()
finally:TEACHER_BLOCKED.reset(token)
key=contract_id(_contract(0));file=store.path/(key+".apm")
blob=Packed.read(file,bytes.fromhex(key))
_save(HERE/"serving-readback.json",{"development":logs,"ram":check_ram,"packed":cpp,"sleep":images,
     "checkpoint_bytes":file.stat().st_size,"program_bytes":len(blob.program),"contract_bytes":len(blob.contract),
     "evidence_bytes":len(blob.provenance),"authority_checkpoint_bytes":(store.path/(contract_id(AUTHORITY)+".apm")).stat().st_size})
print(check_ram,cpp,[v["passed"] for v in images])
