"""Predeclare the substitution ablation on a two-person reported file transfer."""
import json
from hashlib import sha256
from pathlib import Path
from itertools import product
from collections import Counter

D=Path(__file__).resolve().parent
q=["who was the sender of the file", "who was the receiver of the file"]
events=[("@0 gave @1 the file", "@0 handed @1 the file"),
        ("the file was handed to @0 by @1", "the file was given to @0 by @1")]
def render(event,names):
    phrase=event.replace("@0",names[0]).replace("@1",names[1])
    return phrase[0].upper()+phrase[1:]+"."
def sentence(goal,event,names):
    return goal.capitalize()+"?\n"+render(event,names)
rows={}
def add(group,text,expected=None,question=None,event=None):
    if text in rows:
        assert expected==rows[text]["expected"]
        return
    rows[text]=dict(id=f"U{len(rows)+1:03}",block=group,prompt=text,expected=expected,question=question,event=event)
for role,passive,swap in product(range(2),repeat=3):
    orig=q[role]
    goals=(orig,orig.replace('who ','which person '))
    ev=events[passive]
    people=['Leona','Rafi'] if swap==0 else ['Rafi','Leona']
    mapping=people[::-1] if passive else people
    answer=mapping[role]
    for ask,action in product(range(2),repeat=2):
        label=(("known","question")[ask] if not action else ("event","both")[ask])
        text=sentence(goals[ask],ev[action],people)
        idx=text.index(answer)
        add(label,text,dict(answer=answer,span=[idx,idx+len(answer)],index=people.index(answer)),
            goals[ask],ev[action])
    question=goals[1].capitalize()+"?"
    body=render(ev[1],people)
    text=question+"\n"+body
    for label,value in [("modality",text.replace('?\n','?\nPossibly ')),
                        ("different object",text.replace('the file?', 'the note?')),
                        ("no event",question+'\nThis never happened: '+body),
                        ("conflicting senders",text+" "+render(ev[1],people[::-1])),
                        ("multiple outputs",text.replace('?\n','? Give both names.\n')),
                        ("no person",text.replace(answer,'Nobody')),
                        ("weak evidence",sentence(goals[1],"@0 offered @1 the file" if not passive else
                             "the file was offered to @0 by @1",people)),
                        ("missing role",text.replace(answer,"Someone"))]:
        add("control "+label,value)
    # Mixing a finite verb with a participle through a shared surface form
    # can produce invalid English. These are scored as a separate warning.
    ungrammatical=("@0 given the file to @1" if not passive else "@0 was gave the file by @1")
    add("grammar warning",sentence(goals[1],ungrammatical,people))
data=list(rows.values())
payload=(json.dumps(data,indent=2)+"\n").encode()
path=D/"substitutions.json"
if path.is_file():assert path.read_bytes()==payload
else:
    with path.open('xb') as f:f.write(payload)
print(sha256(payload).hexdigest(),Counter(x["block"] for x in data))
