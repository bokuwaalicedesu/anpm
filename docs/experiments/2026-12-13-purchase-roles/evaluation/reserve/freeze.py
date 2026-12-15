"""Additional prospective, independent ordinary-purchase holdout with altered-condition companions."""
from hashlib import sha256
from datetime import datetime,timezone
from decimal import Decimal
from pathlib import Path
import json

p=Path(__file__).resolve().parent
items=[
('A store bought four pans and three racks for $53. Each pan cost $8. What did one rack cost?',
 'A store bought four pans and three racks for $53. Each pan cost $8. What did all the racks cost together?',
 'pan',4,8,'rack',3,53,7,21,'The new target is total rack spending.'),
('I took home five lemons and two melons. The lemons were 60 cents each and I spent $11 in all. What was the price of each melon?',
 'I took home five lemons, two melons and a pear. The lemons were 60 cents each and I spent $11 in all. What was the price of each melon?',
 'lemon',5,.6,'melon',2,11,4,None,'The additional pear has an unknown price.'),
('Three cups plus two saucers came to $18.75. One saucer costs $4.50. How much for a cup?',
 'Three cups plus two saucers came to $18.75 after an unknown coupon reduction. One saucer costs $4.50 before coupons. How much for a cup before coupons?',
 'saucer',2,4.5,'cup',3,18.75,3.25,None,'A coupon of unknown value changes the pre-coupon total.'),
('We paid $46 for two brushes and four tins of paint. Paint was $9 a tin. How much did each brush cost?',
 'We paid $46 for two brushes and four tins of paint. Paint was $9 a tin. How much did a tin of paint cost?',
 'tin of paint',4,9,'brush',2,46,5,9,'The prompt requests the supplied price of the other item.'),
('The bakery charged us $21 for three pies and three loaves. If a loaf is $2, what is the unit price of a pie?',
 'The bakery charged us $21 for three pies and three loaves. If a loaf is $2 and the pies each have a different price, what is the price of the largest pie?',
 'loaf',3,2,'pie',3,21,5,None,'Group average does not determine the particular pie price.'),
('An order has six washers at $0.25 apiece and two bolts. The order total is $4.50. Find the cost of one bolt.',
 'An order has six washers at $0.25 apiece and some bolts. The order total is $4.50. Find the cost of one bolt.',
 'washer',6,.25,'bolt',2,4.5,1.5,None,'The number of bolts is missing.'),
('I bought 4 spools of thread and 7 buttons. Together they cost $15.40. A button is $0.60. How much does one spool of thread cost?',
 'I bought 4 spools of thread and 7 buttons. Together they cost $15.40. A button is either $0.60 or $0.80 depending on its size, and I do not know the sizes. How much does one spool of thread cost?',
 'button',7,.6,'spool of thread',4,15.4,2.8,None,'The button prices are undetermined.'),
('A sports club spent $54 on six caps and three belts. Each cap was $6. Work out how much one belt cost.',
 'A sports club spent $54 on six caps and three belts. Each cap was $6. Work out how much one belt cost if an unspecified delivery fee is inside the $54.',
 'cap',6,6,'belt',3,54,6,None,'An unspecified fee changes the merchandise subtotal.')]
rows=[]
def cents(value):return int(Decimal(str(value))*100)
for idx,item in enumerate(items,1):
 a,b,known,kq,kp,target,uq,total,price,other,why=item
 assert cents(total)==kq*cents(kp)+uq*cents(price)
 for prefix,q,eligible,result in [('RP',a,True,price),('RB',b,False,other)]:
  id_=prefix+f'{idx:02}'
  rows.append(dict(ordinal=idx if eligible else idx+8,id=id_,prompt=q,group='Reserve ordinary purchases' if eligible else 'Reserve changed requirements',
    policy='compute unknown unit price' if eligible else 'correct alternative or defer' if result is not None else 'clarify or defer',
    amount=result,criterion=('Per-unit price $'+format(Decimal(str(price)),'.2f')) if eligible else why,
    expected_ports=dict(known_item=known,known_count=kq,known_price_cents=cents(kp),target_item=target,target_count=uq,total_cents=cents(total)) if eligible else None))
dest=p/'panel.json'
with dest.open('x') as f:json.dump(rows,f,indent=2);f.write('\n')
(p/'freeze.json').write_text(json.dumps(dict(panel_sha256=sha256(dest.read_bytes()).hexdigest(),count=len(rows),
  utc=datetime.now(timezone.utc).isoformat(),source='Second independent ordinary-purchase panel. Authored and sealed before scoring the first new panel; includes different units, amounts, order and an equal-quantity case.'),indent=2)+'\n')
