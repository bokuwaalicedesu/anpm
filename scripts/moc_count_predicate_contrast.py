"""Teach small closed affirmative frames by two groundings and a contrary control."""
from hashlib import sha256
import json,re
from pathlib import Path
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call, obj, STRING
from moc_router_cycle import _lock,_save

VERSION="count-typed-clause-contrasts-v1"
CASES={
    'ordered':(
        'The places are distinguishable so trading unlike selections at two places changes the result.',
        'Exchanging unlike selections always leaves the result unchanged.',
        "If red and green change places, does the text distinguish the two results? YES, NO or UNSURE.",
        "Two different colors exchange their locations while everything else stays fixed. Under just the sentence, must the result be considered different?"),
    'filled':(
        'Every place receives exactly one choice in a complete result, never zero.',
        'A place can be left vacant in a complete result.',
        'Under just this sentence, is exactly one entry obligatory at each location in a complete result? YES, NO or UNSURE.',
        'If a place is left vacant, does the text guarantee that the result is incomplete?'),
    'independent_reuse':(
        'Whichever entry appeared earlier, all the same alternatives may be chosen again independently for this place.',
        'Once used, a choice is removed for later places.',
        'Can any earlier choice still be used here without a restriction from earlier selections? YES, NO or UNSURE.',
        'Suppose green has already appeared. Do the words guarantee green and every other original option are still available?'),
    'total_count':(
        'The speaker asks for the count of all complete assignments of the choices to the places.',
        'The speaker asks for an example of a result, which a number alone cannot provide.',
        'Would a number counting the complete assignments answer exactly what the speaker requests? YES, NO or UNSURE.',
        'The response is solely an integer counting all completed configurations. Would this fully answer the question posed?'),
}
TOKENS=['red','blue','green']
STYLE=[
    'Give examples equivalent to the required claim. Use the type nouns "slot", "color", "design" as appropriate. Write three different phrasings in a workshop.',
    'Give examples equivalent to the claim. Use the type nouns "event", "tone", "signal" as appropriate. Write three different phrasings in everyday conversation.',
    'Give examples equivalent to the claim. Use the type nouns "cell", "symbol", "pattern" as appropriate. Write three stylistically different phrasings in a textbook.',
    'Use the type nouns "step", "move", "route" as appropriate. Give a declarative, a conversational, and an imperative alternative.',
]
TYPES=[('slot','color','design'),('event','tone','signal'),('cell','symbol','pattern'),('step','move','route')]
ALLOWED=['YES','NO','UNSURE']
def acquire(store):
    root=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());root.mkdir(exist_ok=True,parents=True)
    with _lock(root/'acquire.lock'):
        return _acquire(root)
def _acquire(root):
    ret=[]
    for g,(goal,anti,check,other) in CASES.items():
        for i,style in enumerate(STYLE):
            key=g+'-'+str(i)
            uid,found=call(root,'write-'+key,
                'Create four SHORT independently meaningful sentences. Each must stand alone in plain English. '
                'Do not merely introduce a topic. The first three must assert the specified positive fact; use genuinely different verbs and surface forms. '
                'The fourth must assert the specified contrary fact. Do not mention a formula or use numbers other than one. '
                'Do not use quotation marks. Stay under fifteen words per sentence.',
                style+'\nPositive fact: '+goal+'\nContrary fact: '+anti,obj({k:STRING for k in ('a','b','c','d')}))
            # Keep a negative and an unrelated/undetermined control in each blind grading pack.
            examples={k:v.strip() for k,v in found.items()};examples['e']='The paper is on my desk.'
            unique=len({v.casefold() for v in examples.values()})==5
            valid=set('abc') if unique else set()
            verifiers=[]
            for probe,test in enumerate((check,other)):
                ordered=sorted(examples,key=lambda k:sha256((key+k+str(probe)).encode()).hexdigest())
                named={chr(80+j):examples[k] for j,k in enumerate(ordered)}
                wid,res=call(root,'grade-'+str(probe)+'-'+key,
                    'Read each sentence separately. Check the exact claim from the text alone. YES means it follows; NO means the text rules it out; '
                    'UNSURE means the text leaves it open. Never assume omitted conditions. The labels may repeat in any order.',
                    test+'\n'+'\n'.join(k+': '+v for k,v in named.items()),
                    obj({k:{'type':'string','enum':ALLOWED} for k in named}))
                answers={k:res[chr(80+j)] for j,k in enumerate(ordered)}
                if answers['d']=='YES' or answers['e']!='UNSURE':valid.clear()
                valid={k for k in valid if answers[k]=='YES'}
                verifiers.append(wid)
            for k in sorted(valid):
                ret.append(dict(guard=g,phrase=examples[k],type_nouns=TYPES[i],teacher_id=uid,verifier_ids=verifiers,
                                contrary=examples['d']))
            _save(root/'qualified.json',dict(version=VERSION,completed=key,examples=ret))
    return ret
