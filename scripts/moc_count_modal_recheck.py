"""Use finite illustrative countermodels when a lexical survey fails its control."""
from hashlib import sha256
import json
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call,STRING,obj
from moc_count_modal_words import VERSION
from moc_router_cycle import _lock,_save

TRIALS={
 'many':(
  'Complete the following short expression: "The same bell can ring _____ times." Supply different single quantifiers allowing it to ring at least twice, in ordinary everyday English.',
  [('In "the same bell can ring {x} times", is ringing it more than once allowed by the quantity modifier?','at most one','zero'),
   ('I am allowed to use the same symbol {x} times. Would this permit multiple appearances without violating the stated quantity?','at most one','zero')]),
 'collective':(
  'Complete "use the _____ symbol as before" with single words explicitly meaning the identical symbol, or "no_candidate" when there is no other word. Avoid words about a similarly-colored but different object.',
  [('I use the {x} token as last time. Is the referent identical to the one used last time?','other','different'),
   ('She selected the {x} item as yesterday. Does her statement assert identity rather than merely similar appearance?','other','different')]),
 'persistence':(
  'Fill "the symbol will _____ available after being selected" with different single verbs signifying continued availability. Return no_candidate if no synonymous natural alternative.',
  [('A marker is usable now. It will {x} usable after being taken. Does the stated situation guarantee uninterrupted availability?','stop being','cease to be'),
   ('One blue option is currently available. It will {x} available after I select blue. Does the description assure I can still select blue again?','stop being','cease to be')]),
 'permission':(
  'Provide natural common words that fit "Repetition is _____ under the rules" and explicitly permit repetition as an option, without requiring it.',
  [('Repetition is {x} according to the rules. Is it permitted to choose A followed by A without violating this specific rule?','prohibited','forbidden'),
   ('Repetition is {x}. Does this rule allow ABBA to use B more than once?','prohibited','forbidden')]),
 'unlimited':(
  'Supply adjectives or participles to complete "the supply of this letter is _____" meaning any number of copies are available.',
  [('The supply of copies is {x}. Is there a guaranteed lack of any finite upper bound?','limited','capped'),
   ('The supply of copies is {x}. Could shortages of that letter be ignored for patterns of any finite size?','limited','capped')]),
}
def acquire(store):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration())/'finite-v1';folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'lock'):
        return _acquire(folder)
def _acquire(folder):
    data={}
    for k,(ask,tests) in TRIALS.items():
        uid,result=call(folder,k+'-source','Propose four different common English single words, no definitions, one per field. A repetition is better than a wrong synonym.',ask,obj({chr(65+i):STRING for i in range(4)}))
        ws=sorted({w.strip().lower() for w in result.values() if w.strip().isalpha()})
        survivors=set(ws);ids=[]
        for j,(template,n1,n2) in enumerate(tests):
            mixed=sorted([*ws,n1,n2],key=lambda s:sha256((s+str(j)+k).encode()).digest());labels={chr(65+h):w for h,w in enumerate(mixed)}
            gid,res=call(folder,k+'-verify-'+str(j),'Independently consider each miniature scenario. Output true only for a guarantee or explicit permission; an unknown statement is false.',
                '\n'.join(label+' '+template.format(x=w) for label,w in labels.items()),obj({label:{'type':'boolean'} for label in labels}))
            checked={w:res[label] for label,w in labels.items()}
            if checked[n1] or checked[n2]:survivors.clear()
            survivors={w for w in survivors if checked[w]};ids.append(gid)
        data[k]=[dict(term=w,teacher_id=uid,checks=ids) for w in sorted(survivors)]
        _save(folder/'qualified.json',dict(completed=k,terms=data))
    return data
