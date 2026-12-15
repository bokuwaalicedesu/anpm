"""Train, validate and reopen predicate compositions for the admitted count graph."""
from base64 import b85encode, b85decode
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import zlib

from moc_context_links import contract_id
from moc_count_meaning import VERSION, Predicates, build
from moc_count_operand_context import build as fit_operands, predict as bind_operands
from moc_repeated_choices import CONTRACT, graph
from moc_router_cycle import _lock

def _contract(i):
    return dict(domain='basic_math',operation='compose_count_predicates',policy=VERSION,generation=i)

def _latest(store):
    if not store.lookup_execution(_contract(0)):return None
    lo,hi=0,1
    while store.lookup_execution(_contract(hi)):lo,hi=hi,hi*2
    while hi-lo>1:
        mid=(lo+hi)//2
        if store.lookup_execution(_contract(mid)):lo=mid
        else:hi=mid
    return lo,store.lookup_execution(_contract(lo))['program']

def compile_model(rows,hints,lex):
    data=build(rows,hints,lex)
    data['roles_model']=fit_operands(rows)
    return data

class Reader:
    def __init__(self,data):
        self.model=Predicates(data)
        self.roles=data['roles_model']
        self.sources=set(data.get('sources',()))

    def read(self,prompt):
        proposal=bind_operands(self.roles,prompt)
        if not proposal and not self.model.enumeration(prompt):
            return None,{'stop':'no certified operand agreement'}
        return self.model.inspect(prompt,proposal)

@lru_cache(maxsize=2)
def _unpack(s):
    compressed=b85decode(s.encode('ascii'))
    decoder=zlib.decompressobj()
    blob=decoder.decompress(compressed,2_000_000)
    if not decoder.eof or decoder.unused_data:raise ValueError('Invalid predicate model')
    return Reader(json.loads(blob))

def lookup(store,prompt):
    last=_latest(store)
    if not last:return None
    gen,program=last
    if len(program)!=2 or program[0]!=VERSION:return None
    dims,evidence=_unpack(program[1]).read(prompt)
    if dims is None:return None
    return dims,dict(evidence,rule_id=contract_id(_contract(gen)),generation=gen,target_contract_id=contract_id(CONTRACT))

def grade(reader,rows):
    hits=[];bad=[]
    for r in rows:
        result,view=reader.read(r['prompt'])
        if result is None:continue
        wanted=r.get('annotation',r)
        if r['qualified'] and (result.choices,result.slots)==(wanted['choices'],wanted['slots']):
            hits.append(r.get('label_id',r.get('id')))
        else:
            bad.append(dict(id=r.get('label_id',r.get('id')),roles=[result.choices,result.slots],prompt=r['prompt']))
    return hits,bad

def prepare(rows,hints,lex,calibration=()):
    # Variants of a source stay together; separately tagged positive and negative
    # prompts from a single teaching scenario must also remain in the same fold.
    by_prompt={}
    for r in rows:
        if not r.get('label_id'):continue
        if r['prompt'] not in by_prompt or not r['qualified']:by_prompt[r['prompt']]=r
    rows=list(by_prompt.values())
    groups=defaultdict(list)
    for r in rows:
        key=r.get('source_group') or sha256(r['prompt'].encode()).hexdigest()
        groups[key].append(r)
    data=compile_model(rows,hints,lex); model=Reader(data)
    hits,errors=grade(model,[*rows,*calibration])
    metrics=dict(sources=len(groups),qualified=sum(r['qualified'] for r in rows),negative=sum(not r['qualified'] for r in rows),
                 accepted=hits,errors=errors,cross_source=[],fold_errors=[])
    # Hold out five disjoint sets; the grouping is deterministic across processes.
    if metrics['qualified']>=6 and metrics['negative']>=6 and len(groups)>=4 and not errors:
        folds=[set(sorted(groups)[i::5]) for i in range(5)]
        for i,test in enumerate(folds):
            train=[r for g,rs in groups.items() if g not in test for r in rs]
            held=[r for g,rs in groups.items() if g in test for r in rs]
            fresh,bad=grade(Reader(compile_model(train,hints,lex)),held)
            metrics['cross_source'].extend(fresh);metrics['fold_errors'].extend(bad)
    approved=bool(metrics['cross_source'] and not metrics['fold_errors'] and not errors)
    metrics['approved']=approved
    return data,metrics

def publish(store,rows,hints,lex,calibration=()):
    rec=store.lookup_execution(CONTRACT)
    if not rec or not rec.get('numeric_qualified') or rec.get('graph')!=graph():
        return {'decision':'withheld','reason':'The underlying count graph is not qualified.'}
    data,audit=prepare(rows,hints,lex,calibration)
    if not audit['approved']:
        return {'decision':'withheld','qualification':audit}
    ids=sorted({r['label_id'] for r in rows if r.get('label_id')})
    data['sources']=ids
    raw=json.dumps(data,sort_keys=True,separators=(',',':')).encode()
    blob=zlib.compress(raw,9)
    program=[VERSION,b85encode(blob).decode('ascii')]
    with _lock(store.path/'count-scope-evidence'/'predicate-publish.lock'):
        latest=_latest(store); source_id=sha256('\n'.join(ids).encode()).hexdigest()
        if latest:
            if latest[1]==program:
                return dict(decision='verified',generation=latest[0],qualification=audit,bytes=len(blob))
            previous=_unpack(latest[1][1])
            if not previous.sources.issubset(ids):
                return dict(decision='withheld',reason='Stale evidence set.',qualification=audit)
            before,_=grade(previous,[*rows,*calibration])
            if set(before)-set(audit['accepted']):
                return dict(decision='withheld',reason='Previous coverage regressed.',qualification=audit)
        gen=latest[0]+1 if latest else 0
        store.admit(_contract(gen),program,dict(teacher_request_id=audit['cross_source'][0],source_digest=source_id,
                                               proof='Witnessed predicates, independent operand readings and whole-source validation'))
    return dict(decision='admitted',generation=gen,bytes=len(blob),qualification=audit)

def inputs(store,rows):
    """Acquire from the configured teacher only in background and reuse durable receipts."""
    from moc_connected_teacher import teacher_configuration
    from moc_count_meaning_words import VERSION as LEX, acquire as words, countercheck
    from moc_count_meaning_curriculum import VERSION as TASKS, acquire as tasks
    from moc_count_meaning_examples import VERSION as HINTS, train as hints
    config=teacher_configuration(); identity=contract_id(config)
    root=store.path/'count-scope-evidence'
    word_dir=root/LEX/sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    hint_dir=root/'meaning-examples'/identity/HINTS
    task_dir=root/TASKS/identity
    with _lock(root/'predicate-teacher.lock'):
        hp=hint_dir/'checked.json'
        status=json.loads(hp.read_bytes()) if hp.is_file() else {}
        hpairs=status['pairs'] if status.get('completed')=='unrestricted' else hints(hint_dir)
        cp=task_dir/'curriculum.json'
        completed=json.loads(cp.read_bytes()) if cp.is_file() else {}
        from moc_count_meaning_curriculum import SPECS
        if len(completed.get('decisions',[]))==len(SPECS):
            examples=completed['examples']
        else:examples=tasks(task_dir)
        wp=word_dir/'interventions'/'verified.json'
        lex=json.loads(wp.read_bytes()) if wp.is_file() else countercheck(word_dir,rows,words(word_dir))
    return [*rows,*examples],hpairs,lex


def update(store,rows,hints,calibration):
    from moc_ram_guard import require_headroom
    if sum(bool(r.get("qualified")) for r in rows)<6 or sum(not r.get("qualified") for r in rows)<6:
        return {"decision":"withheld","reason":"Too few independent positive and negative sources."}
    require_headroom()
    training,extra,lexicon=inputs(store,rows)
    require_headroom()
    all_hints=[*hints,*extra]
    primary=publish(store,training,all_hints,lexicon,calibration)
    from moc_count_relational_store import extras as relational_evidence,publish as publish_relations
    role_rows,operations,statements,actions,widths=relational_evidence(store,rows)
    require_headroom()
    primary["relations"]=publish_relations(store,training,role_rows,all_hints,lexicon,operations,statements,actions,widths,calibration)
    return primary
