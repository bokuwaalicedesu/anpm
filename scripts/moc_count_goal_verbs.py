"""Learn which request verbs ask for the number of feasible finished outputs."""
from collections import defaultdict
import json
from hashlib import sha256
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call,STRING,obj
from moc_count_meaning import stem,tokenize
from moc_router_cycle import _lock,_save
VERSION='count-goal-predications-v1'
def acquire(store,rows):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'lock'):
        return _acquire(folder,rows)
def _acquire(folder,rows):
    candidates=defaultdict(set)
    for r in rows:
        if not r.get('qualified'):continue
        text=r['prompt']
        for w,a,b in tokenize(text):
            surf=text[a:b].lower()
            if surf.endswith('ed') and w.isalpha():candidates[w].add(r['label_id'])
    uid,response=call(folder,'goal-verbs','Give eight different common English single-word verbs meaning to submit a discrete input, to type an input, or to create a permitted final output. '
        'Focus on entering a complete sequence at a keypad, computer or game. Use dictionary forms.', 'A person can ___ a complete sequence.',obj({chr(65+i):STRING for i in range(8)}))
    for w in response.values():
        if w.strip().isalpha():candidates[w.strip().lower()].add(uid)
    result=[]
    for w,ids in sorted(candidates.items()):
        if len(w)<3:continue
        checks=[]
        for i,(s,n) in enumerate([('A game console takes exactly these valid command sequences: AA, AB, BA and BB.',4),('A terminal accepts exactly three valid full codes: AAB, ABA and BAA.',3)]):
            questions={'target':f'How many distinct valid sequences can a user {w} into this device?', 'unsupported':'How many codes can this user memorize? The user’s memory capacity is unspecified.'}
            order=sorted(questions,key=lambda k:sha256((k+w+str(i)).encode()).digest());labels={chr(65+j):k for j,k in enumerate(order)}
            vid,res=call(folder,w+str(i),'Read each question literally. Only answer a number when it follows uniquely from the facts. '
                  'If the verb describes a different ability or is ungrammatical, use -1. Return a separate integer per question.',
                  s+'\n'+'\n'.join(label+' '+questions[k] for label,k in labels.items()),obj({label:{'type':'integer'} for label in labels}))
            rr={k:res[label] for label,k in labels.items()}
            if rr!={'target':n,'unsupported':-1}:break
            checks.append(vid)
        if len(checks)==2:result.append(dict(term=w,teacher_id=sorted(ids)[0],checks=checks))
        _save(folder/'qualified.json',dict(terms={'request_verb':result},last=w))
    return result

def confirm_submissions(store):
    f=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration())
    if not (f/'goal-verbs.json').exists():return []
    base=json.loads((f/'goal-verbs.json').read_bytes())
    candidates={w.strip().lower() for w in json.loads(base['native']['answer']).values() if w.strip().isalpha()}
    out=[];d=f/'functional';d.mkdir(exist_ok=True)
    with _lock(d/'lock'):
        for w in sorted(candidates):
            ids=[]
            for i,inst in enumerate((
                'A terminal accepts exactly 7 possible complete codes, each freely accessible. The operator has memorized just 2. ',
                'There are exactly 5 allowed command strings, all of which the console will receive. The user has memorized 1, and written copies of all others are available. ')):
                target=f'How many different allowed codes can the operator {w} at the terminal using all available information?'
                opposite='How many different codes has the operator memorized?'
                vals=(7,2) if not i else (5,1)
                questions=[target,opposite] if not i else [opposite,target]
                vid,result=call(d,w+str(i),'Solve two reading-comprehension questions about the same passage, preserving the distinct action requested by each. Answer a decimal integer or -1 if not determined.',
                    inst+'\nA '+questions[0]+'\nB '+questions[1],obj({k:{'type':'integer'} for k in ('A','B')}))
                if (result['A'],result['B'])!=(vals if not i else vals[::-1]):break
                ids.append(vid)
            if len(ids)==2:out.append(dict(term=w,teacher_id=base['native']['id'],checks=ids))
        _save(d/'qualified.json',dict(terms={'request_verb':out}))
    return out
