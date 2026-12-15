"""Freeze a name selection test for the first height lesson. Uses no model or application code."""
import json
from pathlib import Path
from hashlib import sha256

seed = "Who is taller?\nIvy is taller than Leon."
tests = [
    ("Name substitution","Who is taller?","Talia is taller than Casper.", "Talia",0,
     "Who is taller?", "Talia is as tall as Casper."),
    ("Reverse requested role","Who is shorter?", "Casper is taller than Talia.", "Talia",1,
     "Who is shorter?", "Casper is not taller than Talia."),
    ("Converse event","Who is taller?", "Talia is shorter than Casper.", "Casper",1,
     "Who is taller?", "Talia may be shorter than Casper."),
    ("Change question prefix and direction","Which person is shorter?", "Casper is shorter than Talia.", "Casper",0,
     "Which person is younger?", "Casper is shorter than Talia."),
    ("Different event verb","Who is shorter?", "Talia stands taller than Casper.","Casper",1,
     "Who is shorter?", "Talia stands beside Casper."),
    ("Different question phrasing","Who is the taller of the two?", "Casper is shorter than Talia.","Talia",1,
     "How much taller is Talia?", "Casper is shorter than Talia."),
]
rows=[]
for n,(tag,q,b,answer,pos,nq,nb) in enumerate(tests,1):
    prompt=q+'\n'+b
    start=prompt.index(answer)
    assert pos==int(start==max(prompt.index("Talia"),prompt.index("Casper")))
    expected=dict(answer=answer,index=pos,span=[start,start+len(answer)])
    rows.append(dict(id=f'H{n}',kind="positive",block=tag,prompt=prompt,expected=expected))
    rows.append(dict(id=f'C{n}',kind="control",block=tag,prompt=nq+'\n'+nb,expected=None))
data=dict(seed=seed,inputs=rows)
s=(json.dumps(data,indent=2)+"\n").encode()
p=Path(__file__).resolve().parent/'panel.json'
if p.exists():assert p.read_bytes()==s
else:
    with p.open("xb") as f:f.write(s)
print(sha256(s).hexdigest())
