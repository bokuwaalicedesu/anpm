"""Engineering interventions on licensed utterance families and their opposite readings."""
import hashlib
import json
from pathlib import Path
from fractions import Fraction
designs=[
    ("Cory took home five rulers and two erasers. The rulers were sixty cents each and Cory spent eleven dollars in all. How much did each eraser cost?",(5,2,60,1100),"Cory spent","Ivan spent"),
    ("One brush costs three dollars. Nila spent $25 on two jars of glue and three brushes. What did one jar cost?",(3,2,300,2500),"one jar","one brush"),
    ("We paid $19 for three bottles of milk and two baskets. Milk was 5 dollars a bottle. Find the cost of one basket.",(3,2,500,1900),"a bottle","a gallon"),
    ("The order total is $39. Dara bought three mugs and two plates. If a plate is $6, how much for a mug?",(2,3,600,3900),"a plate is $6","two plates are $6 together"),
    ("An order has eight hooks at forty cents apiece and three screws. The order total is $5. What did one screw cost?",(8,3,40,500),"forty cents apiece","forty cents altogether"),
    ("Each pen was 25 cents. We bought two pads and four pens. Together they cost $12. How much did each pad cost?",(4,2,25,1200),"25 cents","25 yen"),
    ("Finn spent twelve dollars on two loaves and two rolls. A loaf is $4. What did one roll cost?",(2,2,400,1200),"A loaf is","Either item is"),
    ("Mara paid forty dollars for three spools of thread and four buttons. If a button is $4, find the cost of one spool of thread.",(4,3,400,4000),"a button is $4","a button is discounted by $4"),
    ("Luka bought three plates and two cups. Together they cost $23. If each cup was $4, work out how much one plate cost.",(2,3,400,2300),"Together they cost","Including postage they cost"),
    ("I bought 2 lamps and 3 buckets for $21. A lamp costs six dollars. How much does each bucket cost?",(2,3,600,2100),"A lamp costs six dollars","The two lamps together cost six dollars"),
    ("Together they cost $26. We bought two tins of coffee and three spoons. Coffee was $7 a tin. What did one spoon cost?",(2,3,700,2600),"Coffee was","Tea was"),
    ("Omar paid $16 altogether. Omar bought 2 socks and 3 belts. Each sock cost $2. What did one belt cost?",(2,3,200,1600),"Omar bought","Ella bought")
]
rows=[]
for i,(prompt,v,earlier,later) in enumerate(designs):
    k,u,p,total=v
    amount=Fraction(total-p*k,u)
    assert amount.denominator==1 and amount>0
    assert prompt.count(earlier)==1
    rows.append(dict(id=i+1,prompt=prompt,expected=int(amount),roles=list(v)))
    rows.append(dict(id=-(i+1),prompt=prompt.replace(earlier,later),expected=None))
target=Path(__file__).with_name('development-cases.json')
with target.open('x') as f:
    f.write(json.dumps(rows,indent=2)+'\n')
print(hashlib.sha256(target.read_bytes()).hexdigest())
