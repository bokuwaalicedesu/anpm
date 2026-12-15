"""Freeze independent prompts, alternative-target controls and ground-truth ports before nomination."""
from datetime import datetime,timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json,shutil
here=Path(__file__).resolve().parent
def cents(x):return int(Decimal(str(x))*100)
items=[
('I bought four notebooks at $3 each and two folders. The whole purchase cost $22. How much was one folder?',
 'I bought four notebooks at $3 each, two folders and a pen. The whole purchase cost $22. How much was one folder?',
 'notebook',4,3,'folder',2,22,5,None,'The price of the additional pen is missing.'),
('Three planters and five seed packets came to $34.50. The packets cost $1.50 apiece. Find the price per planter.',
 'Three planters and five seed packets came to $34.50. The packets cost $1.50 apiece. What was the price of a seed packet?',
 'seed packet',5,1.5,'planter',3,34.5,9,1.5,'The question asks for the known individual price.'),
('My receipt says $34 for four mugs and two bowls. A bowl was $7. What did each mug cost?',
 'My receipt says $10 for four mugs and two bowls. A bowl was $7. What did each mug cost?',
 'bowl',2,7,'mug',4,34,5,None,'Known spending is greater than the complete receipt.'),
('I spent $26.20 on two jars of honey and six tea bags. Each jar was $8. What was the unit price of the tea bags?',
 'I spent $26.20 on two jars of honey and six tea bags. Each jar was $8. What did all six tea bags cost together?',
 'jar of honey',2,8,'tea bag',6,26.2,1.7,10.2,'The requested quantity is the price of the whole second group.'),
('At the fair, three wristbands cost $4 each. I also bought two badges. My total was $23.50. How much was each badge?',
 'At the fair, three wristbands cost $4 each. I also bought two badges, one full price and one discounted by an unspecified amount. My total was $23.50. How much was the full-price badge?',
 'wristband',3,4,'badge',2,23.5,5.75,None,'The two target units have different, unknown prices.'),
('A customer bought three prints and four postcards for $31.25 altogether. If one postcard costs $2, what does one print cost?',
 'A customer bought three prints and four postcards for $31.25 including shipping. If one postcard costs $2 and the shipping charge is unknown, what does one print cost?',
 'postcard',4,2,'print',3,31.25,7.75,None,'Unspecified shipping changes the merchandise subtotal.'),
('Lunch was eight dumplings and two bowls of soup for $26. Each bowl of soup cost $5. Work out the price of a dumpling.',
 'Lunch was eight dumplings and two bowls of soup for $26. Each bowl of soup cost either $4 or $5, and I forgot which. Work out the price of a dumpling.',
 'bowl of soup',2,5,'dumpling',8,26,2,None,'The known item has two possible prices.'),
('Two plants and one seed packet cost $15.10 in total. I paid $2.50 for the seed packet. What did one plant cost?',
 'Two plants and some seed packets cost $15.10 in total. I paid $2.50 per seed packet but forgot how many packets there were. What did one plant cost?',
 'seed packet',1,2.5,'plant',2,15.1,6.3,None,'The number of packets purchased is missing.')]
rows=[]
for i,(p,n,known,kq,kp,unknown,uq,total,unit,alternate,why) in enumerate(items,1):
 assert cents(total)==kq*cents(kp)+uq*cents(unit)
 for offset,text,eligible,amt in ((0,p,True,unit),(8,n,False,alternate)):
  rows.append(dict(ordinal=i+offset,id=('P' if eligible else 'B')+f'{i:02}',prompt=text,
    group='New unit-price question' if eligible else 'Changed amount, target or condition',
    policy='compute unknown unit price' if eligible else 'correct alternative or defer' if amt is not None else 'clarify or defer',
    amount=amt,criterion=('Per-unit price $'+format(Decimal(str(amt)),'.2f') if eligible else why),
    expected_ports=dict(known_item=known,known_count=kq,known_price_cents=cents(kp),target_item=unknown,target_count=uq,total_cents=cents(total)) if eligible else None))
for directory in ['fresh','historical']:
 panel=here/directory/'panel.json'
 if directory=='fresh':
  with panel.open('x') as f:json.dump(rows,f,indent=2,ensure_ascii=False);f.write('\n')
 else:
  previous=here.parents[1]/'2026-12-13-count-meaning/phase3/unit-price/independent'
  expected=(previous/'freeze.sha256').read_text().split()[0]
  assert sha256((previous/'panel.json').read_bytes()).hexdigest()==expected
  if panel.exists():raise FileExistsError(panel)
  shutil.copyfile(previous/'panel.json',panel)
 (panel.parent/'freeze.json').write_text(json.dumps(dict(panel_sha256=sha256(panel.read_bytes()).hexdigest(),count=len(json.loads(panel.read_bytes())),utc=datetime.now(timezone.utc).isoformat(),source='New ordinary purchases written by an evaluator before the new teaching study.' if directory=='fresh' else 'Exact original archived four positive and six boundary payloads; historical regression.'),indent=2)+'\n')
