"""Re-evaluate candidate modal terms on numeric and identity interventions without other candidate distractors."""
from hashlib import sha256
import json
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call,obj
from moc_count_meaning import stem
from moc_router_cycle import _lock,_save
VERSION='count-functional-interventions-v1'
def acquire(store,rows):
    state=store.path/'count-scope-evidence'
    teach=contract_id(teacher_configuration());d=state/VERSION/teach;d.mkdir(parents=True,exist_ok=True)
    words=state/'count-modality-v1'/teach
    act=state/'selection-affordance-v1'/teach
    if not (words/'many-propose.json').exists() or not (act/'0-proposals.json').exists():return {},[]
    with _lock(d/'lock'):
        return _acquire(d,words,act,rows)
def _acquire(d,words,act,rows):
    proposals=json.loads(json.loads((words/'many-propose.json').read_bytes())['native']['answer'])
    candidates={w.lower().strip() for w in proposals.values() if w.strip().isalpha()}
    data={'many':[],'collective':[]};actions=[]
    def verify(tag,key,first,second):
        receipts=[]
        for i,(a,b) in enumerate([first,second]):
            swap=sha256((key+str(i)).encode()).digest()[0]%2==0
            docs=(b,a) if swap else (a,b)
            wid,answer=call(d,tag+'-'+key+'-'+str(i),
                'These are separate very short language questions. Return a Boolean for each. False if the text is incompatible OR leaves the matter undecided. Never infer anything not stated.',
                '\n'.join(k+' '+v for k,v in zip(('X','Y'),docs)),obj({k:{'type':'boolean'} for k in ('X','Y')}))
            if (answer['X'],answer['Y'])!=(not swap,swap):return []
            receipts.append(wid)
        return receipts
    uid=json.loads((words/'many-propose.json').read_bytes())['native']['id']
    for term in sorted(candidates):
        ids=verify('quantifier',term,
           (f'"The same key can be tapped {term} times." Does this permit a repeat tap?','"The key may be tapped just once." Does this permit a repeat tap?'),
           (f'"Lena may use the mark {term} times." Does this permit more than one use?','"Lena may never use the mark twice." Does this permit more than one use?'))
        if ids:data['many'].append(dict(term=term,teacher_id=uid,checks=ids))
    # Learn candidate identity modifiers from the teacher's signed affirmative descriptions.
    pairs={}
    for row in rows:
        if not row.get('qualified'):continue
        quot=row['annotation']['independent_reuse_evidence'];s=quot.lower().split()
        for j in range(len(s)-2):
            if s[j] in ('the','a','an') and s[j+1].isalpha():pairs.setdefault(s[j+1],row['label_id'])
    for term,uid in sorted(pairs.items()):
        ids=verify('identity',term,
            (f'"Today I used the {term} tool as yesterday." Did I explicitly say that the two tools were identical?','"Today I used a different tool." Did I explicitly say the two tools were identical?'),
            (f'"We chose the {term} letter as before." Does that mean both choices were the identical letter?','"We picked another letter." Does that establish the earlier and later letters were identical?'))
        if ids:data['collective'].append(dict(term=term,teacher_id=uid,checks=ids))
    sources=sorted(act.glob('*-proposals.json'))
    for f in sources:
        receipt=json.loads(f.read_bytes())
        for view in json.loads(receipt['native']['answer']).values():
            v,n,z=[view[k].lower().strip() for k in ('action','object','unrelated')]
            if not all(w.isalpha() for w in (v,n,z)) or v==z:continue
            part=sha256((v+n+z).encode()).hexdigest()[:16]
            ids=verify('action',part,
              (f'The task is to make a discrete selection using a {n}. Someone decides to {v} the {n}. Under the ordinary use of that object, is this an action entering/selecting it?',
               f'Someone simply plans to {z} the {n}, without making an input. Have they entered a selection?'),
              (f'In the context "{receipt["prompt"]}", do people ordinarily {v} a {n} as a way to provide a deliberate selection or mark?',
               f'In that context, someone elects to {z} the {n} without choosing it. Did they provide a selection?'))
            if ids:actions.append(dict(verb=v,noun=n,teacher=receipt['native']['id'],checks=ids))
        _save(d/'qualified.json',dict(terms=data,actions=actions,completed=f.name))
    return data,actions

def confirm_identity(store,rows):
    auth=contract_id(teacher_configuration()); root=store.path/'count-scope-evidence'/VERSION/auth
    names={}
    for r in rows:
        if r.get('qualified'):
            ss=r['annotation']['independent_reuse_evidence'].lower().split()
            for i in range(len(ss)-2):
                if ss[i] in ('the','a','an') and ss[i+1].isalpha():names.setdefault(ss[i+1],r['label_id'])
    folder=root/'referent-v1';folder.mkdir(parents=True,exist_ok=True)
    terms=[]
    with _lock(folder/'lock'):
        for word,uid in sorted(names.items()):
            ids=[]
            for j,subject in enumerate(('color','number')):
                previous=('red','seven')[j]
                docs={
                    'target':f'I first pick {previous}. I pick the {word} {subject} as before. How many distinct {subject}s did I pick across the two events? If unknown answer -1.',
                    'other':f'I pick {previous}. Then I pick a different {subject}. How many distinct {subject}s did I pick across those two events?'}
                order=sorted(docs,key=lambda x:sha256((word+x+str(j)).encode()).digest());labels={chr(65+h):v for h,v in enumerate(order)}
                vid,result=call(folder,word+str(j),'Independently solve the two reference/counting problems. Return just an integer for each; use -1 when no unique result follows.',
                   '\n'.join(k+' '+docs[v] for k,v in labels.items()),obj({k:{'type':'integer'} for k in labels}))
                values={v:result[k] for k,v in labels.items()}
                if values!={'target':1,'other':2}:break
                ids.append(vid)
            if len(ids)==2:terms.append(dict(term=word,teacher_id=uid,checks=ids))
        _save(folder/'qualified.json',dict(terms={'collective':terms}))
    return terms
