"""Exercise a missing port, then run the warmed full planner on an independent store."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter_ns

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_client import ask_moc
from moc_context_links import contract_id, inventory
from moc_grounded import contract
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training

def execute(store,trial,clock):
    start=perf_counter_ns()
    run=ask_moc(trial['prompt'],grounded=True,image=str(ROOT/trial["image"]),desktop_clock=clock,
                admissions_path=store,save=False)
    return run,(perf_counter_ns()-start)/1e6

def measure(directory, trial, clock, repeats, guard):
    subprocess.run(["tar","xzf",str(HERE.parent/"2026-12-12-oven-retail-probe/execution-seed.tar.gz"),"-C",str(directory)],check=True)
    store=RamAdmissions(directory)
    before=store.measure()
    start_links=inventory(store.path)[0]
    first, first_ms=execute(store,trial,clock)
    row=dict(memory_before=before,memory_after=store.measure(),first_ms=first_ms,first_planner=first['planner'],
             certificates_before_bytes=sum(len(v.pack()) for v in start_links),
             certificates_after_bytes=sum(len(v.pack()) for v in inventory(store.path)[0]))
    assert first["planner"]["directory_lookups"]==1 and first['planner']['dendrite_publication']=='qualified'
    totals=[]
    ocr=[]
    for _ in range(repeats):
        guard.check()
        run,ms=execute(store,trial,clock)
        assert run['answer']==first['answer'] and run['planner']['dendrite_hits']==1
        assert run['prompt_rows']==run['decode_rows']==run['planner']['directory_lookups']==0
        totals.append(ms)
        ocr.append(sum(float(n['execution_us'])/1000 for n in run['context_trace']['nodes'] if n['op']=='read_ocr'))
    def stats(values):
        return dict(individual_ms=values,p50_ms=statistics.median(values),
                    p95_ms=sorted(values)[(95*len(values)+99)//100-1])
    row.update(wall=stats(totals),ocr=stats(ocr))
    return row

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--repeats',type=int,default=30)
    args=ap.parse_args()
    if args.repeats<1: ap.error("--repeats must be positive")
    panel=json.loads((HERE/'panel.json').read_text())
    trial=panel['cases'][0]
    with guarded_training() as guard, tempfile.TemporaryDirectory() as tmp:
        directory=Path(tmp)
        public=measure(directory,trial,panel['clock'],args.repeats,guard)
        # Revoke only a temporary copy's numerical recipient. The existing oven path still works.
        borrowed=contract_id(contract({'domain':'retail'}))
        record=directory/(borrowed+'.apm')
        original_sha=sha256(record.read_bytes()).hexdigest()
        record.rename(directory/(borrowed+'.apm.excluded'))
        reopened=RamAdmissions(directory)
        response, wall=execute(reopened,trial,panel['clock'])
        actual=response.get('native',{}).get('rendered_prompt','')
        result=dict(**public, missing_recipient=dict(record=borrowed,original_sha256=original_sha,
                    wall_ms=wall,route=response.get('route'),execution_route=response.get('execution_route'),
                    answer=response.get('answer'),prompt_rows=response.get('prompt_rows'),decode_rows=response.get('decode_rows'),
                    teacher_request=actual,steps=response.get('planner',{}).get('steps',[])),ram=guard.check())
        args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
        assert response['route']=='hybrid' and response['decode_rows']>0
        assert '6.55' in actual and '7 bags' in actual and trial['prompt'] not in actual
        assert '401' in response['answer'] and '45.85' in response['answer']

if __name__=='__main__':
    main()
