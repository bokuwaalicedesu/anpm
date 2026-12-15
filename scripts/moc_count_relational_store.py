"""Persist explicit predicate and role confirmations separately from scored nominations."""
from base64 import b85decode,b85encode
from collections import defaultdict
from hashlib import sha256
from functools import lru_cache
import json,zlib
from moc_context_links import contract_id
from moc_count_predicate_store import compile_model,inputs as base_inputs,grade
from moc_count_meaning import Predicates
from moc_count_relational_scope import learn,Relations,VERSION
from moc_count_operand_context import predict
from moc_count_operand_relations import train,rank,learn_anchors,anchored
from moc_repeated_choices import CONTRACT,graph
from moc_router_cycle import _lock

def contract(i):
    return dict(domain='basic_math',operation='certify_count_relations',policy=VERSION,generation=i)
def latest(store):
    if not store.lookup_execution(contract(0)):return None
    a,b=0,1
    while store.lookup_execution(contract(b)):a,b=b,b*2
    while b-a>1:
        m=(a+b)//2
        if store.lookup_execution(contract(m)):a=m
        else:b=m
    return a,store.lookup_execution(contract(a))['program']
class Reader:
    def __init__(self,data):
        self.core=Relations(Predicates(data['base']),data['proof'])
        self.roles=data['operators'];self.anchors=data['anchors'];self.linear=data['base']['roles_model']
    def read(self,prompt):
        learned=rank(self.roles,prompt)
        anchored_roles=anchored(self.anchors,prompt)
        independent=predict(self.linear,prompt)
        local=self.core.base.numeric(prompt)
        def agree(x,y):
            return x and y and all((x[1][k]['start'],x[1][k]['end'])==(y[1][k]['start'],y[1][k]['end']) for k in ('choices','slots'))
        evidence=[]
        if agree(learned,anchored_roles):evidence.append(learned)
        if agree(independent,local):evidence.append(local)
        if not evidence:return None,{'stop':'no independent operand agreement'}
        if len(evidence)>1 and not agree(*evidence):return None,{'stop':'operand witnesses disagree'}
        return self.core.read(prompt,evidence[0])
def compile_data(rows,role_examples,hints,lex,ops,contrasts,actions,widths):
    role_rows=[*rows,*role_examples]
    return dict(base=compile_model(rows,hints,lex),operators=train(role_rows),anchors=learn_anchors(role_rows),
                proof=learn(rows,ops,contrasts,actions,widths))
def extras(store,rows):
    from moc_count_predicate_contrast import acquire as contrasts
    from moc_count_actions import acquire as actions
    from moc_count_modal_words import acquire as modals
    from moc_count_modal_recheck import acquire as recheck
    from moc_count_slot_interventions import acquire as functional,confirm_identity
    from moc_count_concepts import acquire as concepts
    from moc_count_typed_width import acquire as widths
    from moc_count_goal_verbs import acquire as goal_verbs,confirm_submissions
    from moc_count_operand_lessons import acquire as acquire_roles, VERSION as ROLE_VERSION
    from moc_connected_teacher import teacher_configuration
    from moc_ram_guard import require_headroom
    require_headroom()
    teacher=contract_id(teacher_configuration()); root=store.path/'count-scope-evidence'
    def saved(version,filename,key,callback,condition=lambda d:True):
        p=root/version/teacher/filename
        if p.is_file():
            d=json.loads(p.read_bytes())
            if condition(d):return d[key]
        return callback()
    output={}
    seed=saved('count-object-interventions-v1','types.json','terms',lambda:concepts(store,rows),lambda d:d.get('completed')=='mandatory')
    words=saved('count-modality-v1','qualified.json','terms',lambda:modals(store),lambda d:d.get('completed')=='many')
    finite=saved('count-modality-v1','finite-v1/qualified.json','terms',lambda:recheck(store),lambda d:d.get('completed')=='unlimited')
    core=root/'count-functional-interventions-v1'/teacher/'qualified.json'
    checked=json.loads(core.read_bytes()) if core.is_file() else {}
    if checked.get('completed')=='5-proposals.json':
        function,more_actions=checked['terms'],checked['actions']
    else:
        function,more_actions=functional(store,rows)
    identity=saved('count-functional-interventions-v1','referent-v1/qualified.json','terms',lambda:{'collective':confirm_identity(store,rows)})
    if not (root/'count-goal-predications-v1'/teacher/'goal-verbs.json').is_file():goal_verbs(store,rows)
    input_verbs=saved('count-goal-predications-v1','functional/qualified.json','terms',lambda:{'request_verb':confirm_submissions(store)})
    for group in (seed,words,finite,function,identity,input_verbs):
        for k,items in group.items():output.setdefault(k,[]).extend(items)
    role_f=root/ROLE_VERSION/teacher/'decisions.json'
    role_rows=json.loads(role_f.read_bytes())['rows'] if role_f.exists() else acquire_roles(role_f.parent)
    c=saved('count-typed-clause-contrasts-v1','qualified.json','examples',lambda:contrasts(store),lambda d:d.get('completed')=='total_count-3')
    a=saved('selection-affordance-v1','qualified.json','pairs',lambda:actions(store),lambda d:d.get('completed')==5)
    w=saved('count-measured-outputs-v1','qualified.json','pairs',lambda:widths(store),lambda d:d.get('completed')==3)
    return role_rows,output,c,[*a,*more_actions],w
@lru_cache(maxsize=2)
def _unpack(payload):
    test=zlib.decompressobj()
    raw=test.decompress(b85decode(payload),3_000_000)
    if not test.eof or test.unused_data:raise ValueError('Invalid counting predicate model.')
    return Reader(json.loads(raw))
def lookup(store,prompt):
    checkpoint=latest(store)
    if not checkpoint:return None
    gen,prog=checkpoint
    if len(prog)!=3 or prog[0]!=VERSION:return None
    dims,why=_unpack(prog[2]).read(prompt)
    return (dims,dict(why,rule_id=contract_id(contract(gen)),target_contract_id=contract_id(CONTRACT),generation=gen)) if dims else None

def prepare(rows,role_examples,hints,lex,ops,contrasts,actions,widths,calibration):
    training={r['prompt']:r for r in rows if r['qualified']}
    training.update({r['prompt']:r for r in rows if not r['qualified']})
    rows=list(training.values())
    args=hints,lex,ops,contrasts,actions,widths
    model=compile_data(rows,role_examples,*args);h,bad=grade(Reader(model),[*rows,*calibration])
    groups=defaultdict(list)
    for r in rows:groups[r.get('source_group') or sha256(r['prompt'].encode()).hexdigest()].append(r)
    held=[];errors=[]
    if not bad and len(groups)>=6:
        for i in range(5):
            take=set(sorted(groups)[i::5])
            train=[r for g,rs in groups.items() if g not in take for r in rs]
            test=[r for g,rs in groups.items() if g in take for r in rs]
            reserved={r['prompt'] for r in test}
            extra=[r for r in role_examples if r['prompt'] not in reserved]
            hits,wrong=grade(Reader(compile_data(train,extra,*args)),test)
            held+=hits;errors+=wrong
    audit=dict(accepted=h,unsafe=bad,held_out=held,held_out_errors=errors,source_groups=len(groups))
    return model,audit
def publish(store,rows,role_examples,hints,lex,ops,contrasts,actions,widths,calibration):
    rec=store.lookup_execution(CONTRACT)
    if not rec or not rec.get('numeric_qualified') or rec['graph']!=graph():return {'decision':'withheld','reason':'Missing qualified count operator.'}
    model,audit=prepare(rows,role_examples,hints,lex,ops,contrasts,actions,widths,calibration)
    if audit['unsafe'] or audit['held_out_errors'] or not audit['held_out']:return dict(decision='withheld',qualification=audit)
    ids={r['label_id'] for r in rows}
    key=sha256('\n'.join(sorted(ids)).encode()).hexdigest()
    model['teaching_sources']=sorted(ids)
    blob=zlib.compress(json.dumps(model,separators=(',',':'),sort_keys=True).encode(),9)
    prog=[VERSION,key,b85encode(blob).decode('ascii')]
    with _lock(store.path/'count-scope-evidence'/'publish-relations.lock'):
        previous=latest(store);gen=previous[0]+1 if previous else 0
        if previous:
            if previous[1]==prog:return dict(decision='verified',generation=previous[0],bytes=len(blob),qualification=audit)
            why=json.loads(zlib.decompress(b85decode(previous[1][2])))
            if not set(why['teaching_sources'])<=ids:return dict(decision='withheld',reason='Stale evidence set.')
            old,_=grade(_unpack(previous[1][2]),[*rows,*calibration])
            if set(old)-set(audit['accepted']):return dict(decision='withheld',reason='Existing coverage regressed.',qualification=audit)
        store.admit(contract(gen),prog,dict(teacher_request_id=audit['held_out'][0],source_digest=key,
                                            proof='Numerical role agreement, signed local predicates and grouped boundary validation'))
    return dict(decision='admitted',generation=gen,bytes=len(blob),qualification=audit)
