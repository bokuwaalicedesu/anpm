"""Freeze training text only, plus a held-out set of deliberate role reversals."""
from hashlib import sha256
import json
from pathlib import Path
from fractions import Fraction

folder=Path(__file__).resolve().parent
origin=folder.parent/'evaluation/second/panel.json'
opened=json.loads(origin.read_bytes())
prompts={'R%02d'%r['ordinal']:r['prompt'] for r in opened if 1<=r['ordinal']<=3}
assert len(prompts)==3
tests=[]
def ask(identity,q,v=None):
    expected=None
    if v:
        known_count,unknown_count,price,total,known,unknown=v
        value=Fraction(total-known_count*price,unknown_count)
        assert value.denominator==1
        expected=dict(cents=int(value),known_quantity=known_count,unknown_quantity=unknown_count,
                      known_unit_price=price,total=total,known=known,unknown=unknown)
    tests.append(dict(id=identity,prompt=q,expected=expected))

cases=[
 ('R01',3,6,500,8100,"pan","mug","Our theater",lambda c,d:
     f"Our theater paid $81 for three pans and six mugs. Each {c} was $5. How much did one {d} cost?"),
 ('R02',5,4,350,9550,"binder","eraser","My sister",lambda c,d:
     f"Every {c} cost $3.50. My sister bought 5 binders and 4 erasers for $95.50. Find the price of one {d}."),
 ('R03',6,3,240,5940,"ticket","poster","A local choir",lambda c,d:
     f"The total came to $59.40. A local choir bought three posters and six tickets. If each {c} cost $2.40, how much was one {d}?"),
]
for sid,k,u,p,t,left,right,name,construct in cases:
    for way,first,second,i,j in (('first',left,right,k,u),('reversed',right,left,u,k)):
        q=construct(first,second)
        suffix=f"{sid}-{way}"
        ask(suffix,q,(i,j,p,t,first,second))
        ask(suffix+'-actor',q.replace(name,'Morgan'),(i,j,p,t,first,second))
        hold=[
            ('other-goal',q.replace('one '+second,'one '+first)),
            ('uncertain',q.replace(name,name+' may have')),
            ('negated',q.replace(name,name+' never')),
            ('wrong-subject',q.replace(name,'My bill')),
            ('two-buyers',q.replace(name,name+' and another buyer separately')),
            ('extra-charge',q+' The total includes an unknown shipping charge.'),
            ('group-request',q.replace('one '+second,'all the '+second+'s together')),
            ('wrong-item',q.replace('one '+second,'one necklace')),
        ]
        for tag,bad in hold:ask(suffix+'-'+tag,bad)
for file,data in (('inputs.json',prompts),('engineering.json',tests)):
    path=folder/file
    with path.open('x') as f:f.write(json.dumps(data,indent=2)+'\n')
    print(file,len(data),sha256(path.read_bytes()).hexdigest())
