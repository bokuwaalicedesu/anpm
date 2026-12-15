"""Learn lexical realization of permission, recurrence and persistence with signed controls."""
from moc_count_concepts import acquire as old, call, obj, STRING, contract_id, teacher_configuration, _lock, _save
from hashlib import sha256
from pathlib import Path
VERSION='count-modality-v1'
FRAMES={
 'repeat_noun':('nouns meaning that the same item appears more than once','Does the noun "{x}" describe a further occurrence of the same thing?','There was {x} of the symbol. Does the noun mean there was another appearance of the symbol?',('order','absence')),
 'permission':('adjectives meaning allowed by the rules (not merely physically present)','The action is {x}. Does that explicitly express permission to do it?','Repetition is {x} here. Does the adjective explicitly permit a repeat?',('forbidden','unclear')),
 'availability':('adjectives meaning available to choose or use','This option is {x} for this pick. Does the adjective say it can be selected?','That item remains {x} to the chooser. Does the adjective preserve the ability to choose it?',('unavailable','absent')),
 'persistence':('verbs meaning to continue in an existing state','The options {x} available after each selection. Does the verb mean the original state continues?','The symbols {x} usable on later turns. Is the existing permission preserved by the verb?',('become','seem')),
 'occurrences':('ordinary nouns that count how often an action takes place such as its frequency, individual instances or occasions','This happens several {x}. Is that a grammatical way to say the same event occurs more than once?','I can play the same note many {x}. Does this clearly refer to multiple occurrences?',('colors','notes')),
 'collective':('adjectives describing how the universal set of options or the selected option remains unchanged from one step to another','The {x} selection of letters is available at every step. Does the adjective tell you the set stays unchanged?','Each place uses the {x} palette as the others. Does the adjective expressly equate their palettes?',('smaller','different')),
 'many':('common quantifiers saying more than one occurrence is possible','The same symbol can appear {x} times. Does this word allow multiple occurrences?','A color can be used {x} times in one frame. Is use more than once permitted?',('zero','no')),
}
def acquire(store):
    target=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());target.mkdir(parents=True,exist_ok=True)
    with _lock(target/'acquire.lock'):
        return _acquire(target)
def _acquire(folder):
    data={}
    for k,(definition,f1,f2,controls) in FRAMES.items():
        uid,result=call(folder,k+'-propose','Suggest eight DIFFERENT common English single words satisfying the lexical definition. '
            'Return just one candidate per field. Grammatical inflections are allowed. Never use underscores, labels or quotation marks. Do not repeat a candidate.',definition,obj({chr(65+i):STRING for i in range(8)}))
        candidates=sorted({v.lower().strip() for v in result.values() if v.strip().isalpha()}-set(controls))
        kept=[]
        for i in range(0,len(candidates),4):
            subset=candidates[i:i+4]; passed=set(subset);ids=[]
            for j,frame in enumerate([f1,f2]):
                words=sorted([*subset,*controls],key=lambda t:sha256((t+k+str(j)).encode()).digest());labels={chr(65+h):w for h,w in enumerate(words)}
                vid,res=call(folder,k+'-check-'+str(i)+'-'+str(j),
                    'Answer each lexical/grammar question independently. YES only when the word in its exact sentence supports the conclusion; '
                    'NO when it is ungrammatical or does not establish the conclusion. Each answer may be different.',
                    '\n'.join(label+' '+frame.format(x=w) for label,w in labels.items()),
                    obj({label:{'type':'string','enum':['NO','YES']} for label in labels}))
                scores={w:res[label] for label,w in labels.items()}
                if any(scores[w]!='NO' for w in controls):passed.clear()
                passed={w for w in passed if scores[w]=='YES'};ids.append(vid)
            kept.extend(dict(term=w,teacher_id=uid,checks=ids) for w in sorted(passed))
        data[k]=kept;_save(folder/'qualified.json',dict(completed=k,terms=data))
    return data
