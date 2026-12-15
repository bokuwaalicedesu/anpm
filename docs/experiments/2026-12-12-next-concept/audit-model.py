"""Inspect the frozen comparison model, repeat local costs and remove its learned weights."""
import argparse
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/'scripts'))
from moc_conditional_plan import bind
from moc_next_concept import _load,model_file,nominate


def question(cue):
    return (f"Read the oven setting in Fahrenheit. If the oven reading {cue} 347 °F, "
            "choose four bags of oats. Else select two bags. Each bag costs $3.75. "
            "Report temperature, bag count and subtotal.")


def owned(model):
    seen=set()
    def walk(obj):
        if id(obj) in seen: return 0
        seen.add(id(obj))
        n=sys.getsizeof(obj)
        if isinstance(obj,dict):
            return n+sum(walk(k)+walk(v) for k,v in obj.items())
        if isinstance(obj,(tuple,list,set,frozenset)):
            return n+sum(walk(v) for v in obj)
        if isinstance(obj,memoryview):
            return n+walk(obj.obj)
        return n
    return walk(model)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args()
    path=HERE/'model.json'
    receipts=json.loads((HERE/'training.json').read_text())
    model=json.loads(path.read_text())['model']
    queries=[(r['cue'],r['independent_label']) for r in receipts['examples']]
    queries+=[('is hotter than or equal to','GE'),('is no colder than','GE'),
              ('is not warmer than','LE'),('is cooler than or equal to','LE')]
    # The final four are diagnostics designed after the learning method; no blind accuracy claim.
    sample=[question(cue) for cue,_ in queries]
    with TemporaryDirectory() as tmp:
        zero=Path(tmp)/'zero.json'
        ablated=dict(model)
        ablated['weights']=base64.b64encode(bytes(len(base64.b64decode(model['weights'])))).decode()
        zero.write_text(model_file(ablated))
        rows=[]
        for (cue,expected),prompt in zip(queries,sample):
            r=nominate(prompt,path)
            z=nominate(prompt,zero)
            rows.append(dict(cue=cue,expected=expected,observed=r['label'],passed=(r['label'] or 'X')==expected,
                             witnessed=r.get('witnessed'),composed=r.get('composed'),
                             zero_weight_result=z['decision'],deterministic_matched=bind(prompt) is not None))
    timing={}
    for method,f in [('baseline_bind_only',bind),('warm_nomination_only',lambda q:nominate(q,path))]:
        times=[]
        for _ in range(20):
            for prompt in sample:
                start=perf_counter_ns()
                f(prompt)
                times.append((perf_counter_ns()-start)/1e3)
        timing[method]=dict(n=len(times),p50_us=median(times),p95_us=sorted(times)[(95*len(times)+99)//100-1])
    stat=path.stat()
    data=_load(path,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)
    result=dict(qualified=len(queries)-4,queries=rows,timing=timing,
                file_bytes=stat.st_size,
                int8_weight_bytes=len(base64.b64decode(model['weights'])),
                loaded_payload_python_bytes=owned(data),rule_count=len(model['modifiers']),
                mode_counts=dict(Counter('composed' if r['composed'] else 'observed cue' for r in rows)),
                source_hashes={p.name:sha256(p.read_bytes()).hexdigest() for p in (
                    HERE/'model.json',HERE/'teach.py',HERE/'fit.py',HERE/'lessons.json',HERE/'training.json',
                    HERE.parents[2]/'scripts/moc_next_concept.py',HERE.parents[2]/'scripts/moc_conditional_plan.py')})
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print(result['timing'],result['loaded_payload_python_bytes'],sum(r['passed'] for r in rows))
    if not all(r['passed'] and r['zero_weight_result']=='abstained' for r in rows): raise SystemExit(1)


if __name__=='__main__':main()
