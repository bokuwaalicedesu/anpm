"""Inspect predicate transfer on the released primary diagnostic and source-excluded conditioning."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from develop import data
from moc_count_meaning import Predicates,build
from moc_count_relational_scope import Relations,learn
from moc_count_operand_context import build as op1,predict
from moc_count_operand_relations import train as op2,rank
from moc_repeated_choices import Dimensions
from moc_choice_role_forms import number_spans
D=Path(__file__).resolve().parent;E=D.parent/'evaluation'
read=lambda p:json.loads(p.read_bytes())
def run():
    state=Path.home()/'.local/state/anpm/pathways/count-scope-evidence'
    operators=next(state.glob('count-object-interventions-v1/*/types.json'),None);ops=read(operators)['terms'] if operators else {}
    modal=next(state.glob('count-modality-v1/*/qualified.json'),None)
    if modal:ops.update(read(modal)['terms'])
    actions=[]
    for pat in ('count-modality-v1/*/finite-v1/qualified.json','count-functional-interventions-v1/*/qualified.json','count-functional-interventions-v1/*/referent-v1/qualified.json','count-goal-predications-v1/*/functional/qualified.json'):
        f=next(state.glob(pat),None)
        if f:
            blob=read(f)
            for k,v in blob['terms'].items():ops.setdefault(k,[]).extend(v)
            actions+=blob.get('actions',[])
    f=next(state.glob('selection-affordance-v1/*/qualified.json'),None)
    if f:actions+=read(f)['pairs']
    f=next(state.glob('count-outcome-nouns-v1/*/qualified.json'),None)
    if f:ops['outputs']=read(f)['terms']
    w=next(state.glob('count-measured-outputs-v1/*/qualified.json'),None);widths=read(w)['pairs'] if w else []
    corpus=next(state.glob('count-typed-clause-contrasts-v1/*/qualified.json'),None);contrasts=read(corpus)['examples'] if corpus else []
    rows,hints,lex,cases=data();main=[r for r in read(E/'panel.json')['rows'] if r['id'].startswith(('J','V'))];oracle={r['id']:r['supplied'] for r in read(E/'oracle-primary-scope.json')}
    j_ids={sha256(r['prompt'].encode()).hexdigest() for r in main}
    training=[r for r in rows if r.get('source_group') not in j_ids and sha256(r['prompt'].encode()).hexdigest() not in j_ids]
    model=Relations(Predicates(build(training,hints,lex)),learn(training,ops,contrasts,actions,widths));m1=op1(training);m2=op2(training)
    results=[]
    for r in [*main,*cases]:
        if r['id'].startswith(('H','K','A')):continue
        text=r['prompt'];a=predict(m1,text);b=rank(m2,text)
        if r['id'] in oracle:
            provided=oracle[r['id']]
            if not provided:continue
            c,s=[provided[k]['value'] for k in ('choices','slots')]
            q=Dimensions(c,s),provided
        else:q=a or b
        result,proof=model.read(text,q)
        actual=None if not result else (result.choices,result.slots)
        results.append(dict(id=r['id'],result=actual,correct=actual is not None and (r.get('qualified') or r.get('policy')=='count') and list(actual)==[r['choices'],r['slots']],a=(a[0].__dict__ if a else None),b=(b[0].__dict__ if b else None),proof=proof))
    for tag in ('J','V','T'):
        group=[r for r in results if r['id'].startswith(tag)]
        print(tag,len(group),'hits',[(r['id'],r['correct']) for r in group if r['result']],'stops',Counter(r['proof'].get('stop','pass') for r in group))
    (D/'proposition-diagnostic.json').write_text(json.dumps(results,indent=2)+'\n')
if __name__=='__main__':run()
