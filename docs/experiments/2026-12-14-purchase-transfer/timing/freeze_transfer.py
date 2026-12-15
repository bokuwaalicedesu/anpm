"""Construct changed purchase questions and their matched changes of scope."""
import json
from hashlib import sha256
from pathlib import Path

D=Path(__file__).resolve().parent
cases=[]
for statement,slots in [("X5",("cap","flag",7,4,275,4425)),("X6",("lamp","tray",6,2,360,4080))]:
    a,b,n,m,p,t=slots
    amount=lambda value:f"${value//100}.{value%100:02}"
    for question in (statement,{"X5":"X6","X6":"X5"}[statement]):
        for owner in (1,0):
            x,y,i,j=(b,a,m,n) if owner else (a,b,n,m)
            answer,rem=divmod(t-i*p,j)
            assert answer>0 and not rem
            cross=statement!=question
            condition=bool(owner==cross)
            subtotal=f"{n} {a}s and {m} {b}s"
            total="the grand total was "+amount(t)
            if statement=="X5":
                intro=f"Our association spent {amount(t)} to get {subtotal}. "
            else:
                intro="I picked up "+subtotal+". "
                if cross:intro+=total[0].upper()+total[1:]+". "
            if question=="X5":
                predicate=f"At {amount(p)} for each {x}"
                alternate=predicate+" only with a voucher" if condition else f"At {amount(p)} for all the {x}s together"
                ending=f", how much did a {y} cost?"
            else:
                predicate=f"The {x}s were {amount(p)} apiece"
                alternate=predicate+" only with a voucher" if condition else f"The {x}s were {amount(p)} for the entire group"
                ending=("" if cross else " and "+total)+f". How much was one {y}?"
            name=f"{statement}-{question}-{x}"
            expected=dict(known=x,target=y,known_quantity=i,unknown_quantity=j,known_unit_price=p,total=t,cents=answer)
            for text,tag,grade in [(predicate,"price",expected),
                                   (alternate,"conditional" if condition else "group",None)]:
                cases.append(dict(id=name,arm=tag,crossed=cross,prompt=intro+text+ending,expected=grade))
assert len(cases)==len(set(r['prompt'] for r in cases))==16
raw=(json.dumps(cases,indent=2)+"\n").encode()
p=D/"transfer-inputs.json"
if p.is_file():assert p.read_bytes()==raw
else:p.write_bytes(raw)
print(sha256(raw).hexdigest())
