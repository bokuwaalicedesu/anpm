"""Trace influence of individual coaching sessions after disconnected nomination."""
import json
from pathlib import Path
import sys
from time import perf_counter_ns
from statistics import median
from unittest.mock import patch
from coach import D,PRE,CACHE,identity,RamAdmissions
from moc_purchase_roles import lookup,_latest,decode,_chunks
from moc_router_cycle import _save

label=sys.argv[1]
inputs=json.loads((D/'inputs.json').read_bytes())
targets={'R01':700,'R02':450,'R03':475}
paths={'G4':Path(PRE['candidate']),**{name:CACHE/name for name in inputs},'combined':CACHE/label}
matrix={}
with patch('socket.socket.connect',side_effect=AssertionError('Network disabled')), \
     patch('moc_connected_teacher._complete',side_effect=AssertionError('Teacher disabled')):
    for learner,path in paths.items():
        store=RamAdmissions(path)
        model=decode(_latest(store)[1])
        data={}
        for case,q in inputs.items():
            attempts=[]
            for _ in range(11):
                t=perf_counter_ns()
                out=lookup(store,q)
                attempts.append(perf_counter_ns()-t)
            clauses=[]
            for ts,mark in _chunks(model.tokens(q)):
                learned=model.parse_sentence(ts,mark,q) or model.chart.parse(ts,mark,q)
                clauses.append(dict(text=q[ts[0][1]:ts[-1][2]],roles=sorted({k for d,_ in learned for k in d})))
            data[case]=dict(correct=bool(out and out[0]==targets[case]),reading=out,
                            median_warm_lookup_ns=median(attempts[1:]),lookup_ns=attempts,clauses=clauses)
        print(learner,[name for name,res in data.items() if res['correct']])
        matrix[learner]=dict(identity=identity(store),outcomes=data)
_save(D/('coaching-matrix-'+label+'.json'),matrix)
