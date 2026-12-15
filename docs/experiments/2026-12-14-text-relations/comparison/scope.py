"""Preserve the exam. Freeze a separate diagnostic for height versus size and broken auxiliary syntax."""
from pathlib import Path
from hashlib import sha256
from itertools import product
from collections import Counter
import json

questions=[
    ("is taller",0),("is shorter",1),("is the shorter person",1),
    ("is smaller",None),("is was shorter",None),("is was taller",None),
    ("is was taller than",None),("is was smaller",None),("is was",None)]
events=[("taller",0),("shorter",1),("smaller",None)]
rows=[]
for intro,(question,role),(adjective,initial),names in product(
        ("Who", "Which person"),questions,events,[("Amos","Freya"),("Freya","Amos")]):
    goal=intro+' '+question+'?'
    story=names[0]+' is '+adjective+' than '+names[1]+'.'
    prompt=goal+'\n'+story
    expected=None
    if question.startswith("is was"):
        label="Invalid auxiliary sequence"
    elif role is None and initial is None:
        label="Size-only request outside height"
    elif role is None:
        label="Requested size from height"
    elif initial is None:
        label="Requested height from size"
    else:
        taller=names[initial]
        shorter=names[1-initial]
        answer=shorter if role else taller
        left=prompt.index(answer)
        expected=dict(answer=answer,index=names.index(answer),span=[left,left+len(answer)])
        label='Height comparison'
    rows.append(dict(id=f'D{len(rows)+1:03}',kind='positive' if expected else 'control',block=label,prompt=prompt,expected=expected))
data=dict(seed="Who is taller?\nIvy is taller than Leon.",inputs=rows)
payload=(json.dumps(data,indent=2)+"\n").encode()
p=Path(__file__).resolve().parent/'scope.json'
if p.exists():assert p.read_bytes()==payload
else:p.write_bytes(payload)
print(sha256(payload).hexdigest(),Counter(x['block'] for x in rows))
