"""Measure the released semantic reader and account for the teacher interventions on SSD."""
from collections import Counter
from pathlib import Path
from dataclasses import is_dataclass
from statistics import median
from hashlib import sha256
import json,sys,time,tracemalloc
from moc_admission import ram_admission_store
from moc_count_meaning import concrete_words
from moc_count_relational_store import latest,_unpack
from moc_router_cycle import _save

def deep(root):
    seen=set();pending=[root];size=0
    while pending:
        obj=pending.pop()
        if id(obj) in seen:continue
        seen.add(id(obj));size+=sys.getsizeof(obj)
        if isinstance(obj,dict):pending.extend(obj);pending.extend(obj.values())
        elif isinstance(obj,(tuple,list,set,frozenset)):pending.extend(obj)
        elif hasattr(obj,'__dict__'):pending.append(obj.__dict__)
    return size
D=Path(__file__).resolve().parent;s=ram_admission_store();state=s.path/'count-scope-evidence'
gen,payload=latest(s)
reader=_unpack(payload[2]);heads=concrete_words()
sources=['count-predicate-lexicon-v1','count-typed-clause-contrasts-v1','count-modality-v1','count-functional-interventions-v1','count-goal-predications-v1','count-object-interventions-v1','selection-affordance-v1','count-measured-outputs-v1','count-outcome-nouns-v1','finite-alphabet-constructor-v1']
records={};totals={}
for source in sources:
    found={}
    for fp in (state/source).rglob('*.json'):
        item=json.loads(fp.read_bytes()).get('native')
        if item and item.get('id'):found[item['id']]=item
    records.update(found)
    totals[source]=dict(unique_native_calls=len(found),prompt_positions=sum(x.get('prompt_rows',0) for x in found.values()),decode_positions=sum(x.get('decode_rows',0) for x in found.values()),native_ms=sum(x.get('elapsed_ms',0) for x in found.values()))
from base64 import b85decode
cases=json.loads((D.parent/'evaluation/panel.json').read_bytes())['rows'];test=next(q['prompt'] for q in cases if q['id']=='J04')
times=[];ids=[]
for i in range(80):
    t=time.perf_counter_ns();result,why=reader.read(test);times.append((time.perf_counter_ns()-t)/1e6)
    assert result is not None
from statistics import quantiles
metric=dict(generation=gen,zlib_bytes=len(b85decode(payload[2])),base85_ascii_bytes=len(payload[2]),
        deep_approx_reader_bytes=deep(reader),shared_grammar_nominal_pos_bytes=deep(heads),
        packet_file_sha256=sha256(payload[2].encode()).hexdigest(),warm_reader_p50_ms=median(times),warm_reader_p95_ms=quantiles(times,n=20)[-1],
        trials=len(times),operation='Production relation reader alone, warm RAM, previously exposed problem; excludes graph and application dispatch',
        caveat='sys.getsizeof recursive object-graph estimate excludes native allocator fragmentation, Python runtime, transient work and RSS.',
        teacher_calls=len(records),native=totals)
_save(D/'reader-metrics.json',metric)
print({k:v for k,v in metric.items() if k not in ('native','caveat','operation')})
