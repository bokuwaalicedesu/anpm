"""Compare readers on a previously frozen set of explicit development interventions."""
import json
from fractions import Fraction
from hashlib import sha256
from time import perf_counter_ns
from pathlib import Path
import sys
from moc_purchase_roles import decode,key,snapshot_extensions,Reader
from moc_router_cycle import _save
from preflight import program,store,reader
root=Path(__file__).resolve().parent
cases=root/'development-cases.json'
arms={'original':decode(store.lookup_execution(key(0))['program'][1]),'coached':reader}
semantic=snapshot_extensions(store).get("semantics")
if semantic and '--semantics' in sys.argv:arms['semantic']=Reader(program|dict(semantics=semantic))
results={}
for name,r in arms.items():
    trace=[]
    for case in json.loads(cases.read_bytes()):
        t=perf_counter_ns()
        out=r.read(case['prompt'])
        ns=perf_counter_ns()-t
        actual=out[0] if out else None
        binding=out[1] if out else None
        ok=actual==case['expected']
        if out and case['expected']:
            roles={k:Fraction(v['value']) for k,v in binding['ports'].items()}
            values=[roles["known_quantity"],roles["unknown_quantity"],100*roles['known_unit_price'],100*roles['total']]
            ok=ok and values==case['roles']
        trace.append(dict(id=case['id'],binding=binding,correct=bool(ok),wall_ns=ns))
    results[name]=dict(good=sum(x['correct'] for x in trace if x['id']>0),protected=sum(x['correct'] for x in trace if x['id']<0),trace=trace)
    print(name,results[name]['good'],results[name]['protected'],'failures',[x['id'] for x in trace if not x['correct']])
tag=sys.argv[1]
_save(root/('engineering-'+tag+'.json'),dict(arms=results,cases_sha256=sha256(cases.read_bytes()).hexdigest()))
