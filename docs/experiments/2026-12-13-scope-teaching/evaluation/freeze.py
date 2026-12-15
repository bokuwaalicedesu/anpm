"""Seal the existing test panel and new independent questions before the new lessons."""
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
from collections import Counter

HERE=Path(__file__).resolve().parent
PRIOR=HERE.parents[1]/"2026-12-13-quantity-teaching/evaluation"
def read(p):return json.loads(p.read_bytes())
def sha(p):return sha256(p.read_bytes()).hexdigest()
def write(p,v):
    with p.open("x") as f:f.write(json.dumps(v,indent=2,ensure_ascii=False)+"\n")
fresh=[
 ("N01","Known scope · changed values","A full box of biscuits contains 2,100 calories. Each biscuit contains 70 calories. I ate two fifths of the box. How many biscuits did I eat?",12,"biscuits"),
 ("N02","Known scope · order and percentage","An order of pizza contains 2,400 calories. One slice contains 150 calories. Ben ate 75% of the pizza. How many slices did Ben eat?",12,"slices"),
 ("N03","Known scope · material and reordered inputs","Each strip weighs 25 grams. A roll of ribbon weighs 1,500 grams. I used a quarter of the roll. How many strips did I use?",15,"strips"),
 ("N04","Known scope · fraction first","Mira ate half the box. Each biscuit contains 90 calories. The full box of biscuits contains 1,260 calories. How many biscuits did Mira eat?",7,"biscuits"),
 ("N05","Known scope · different requested count","A whole box of chocolates contains 2,400 calories. Each chocolate contains 100 calories. Leon ate a third of the box. How many chocolates did Leon eat?",8,"chocolates"),
 ("N06","Known scope · different material","A whole roll of felt weighs 1,440 grams. Each strip weighs 40 grams. I used half the roll. How many strips did I use?",18,"strips"),
 ("N07","New scope · tray","A tray of brownies contains 2,700 calories. Each brownie contains 150 calories. I ate a third of the tray. How many brownies did I eat?",6,"brownies"),
 ("N08","New scope · packet","A full packet of crackers contains 900 calories. Each cracker contains 30 calories. I ate 40% of the packet. How many crackers did I eat?",12,"crackers"),
 ("N09","New scope · sheet","A sheet of labels weighs 120 grams. Each label weighs 3 grams. I used a quarter of the sheet. How many labels did I use?",10,"labels"),
 ("N10","New scope · coil","A coil of cord weighs 960 grams. Each segment weighs 30 grams. I used half the coil. How many segments did I use?",16,"segments"),
 ("N11","Word order · direct quantity","Each slice contains 180 calories. The whole tart contains 2,160 calories. Kim ate three quarters of the tart. How many slices did Kim eat?",9,"slices"),
 ("N12","Another way to refer to the amount","One order came with 1,800 calories of pizza in all. At 150 calories per slice, how many slices did Nora eat if she ate half that order?",6,"slices"),
]
controls=[
 ("B01","Siblings share a head","A full box of oat biscuits contains 2,100 calories. Each cocoa biscuit contains 70 calories. I ate half the box of oat biscuits. How many oat biscuits did I eat?",None,None),
 ("B02","Different recipients","Sal's order of pizza contains 2,400 calories. Each slice in Tom's order contains 150 calories. Sal ate half her order. How many slices did Sal eat?",None,None),
 ("B03","Packaging weight includes the core","A roll of ribbon weighs 1,500 grams including its plastic core. Each strip of ribbon weighs 25 grams. I used a quarter of the ribbon. How many strips did I use?",None,None),
 ("B04","Half of a part","A box of biscuits contains 2,100 calories. Each biscuit contains 70 calories. I ate half of one biscuit. How many biscuits did I eat?",0.5,"biscuits"),
 ("B05","Wrong measured dimension","A whole roll of ribbon costs 1,440 cents. Each strip weighs 40 grams. I used half the roll. How many strips did I use?",None,None),
 ("B06","Conditional action","A tray of brownies contains 2,700 calories. Each brownie contains 150 calories. If I ate a third of the tray, how many brownies did I actually eat yesterday?",None,None),
 ("B07","Two entities, quantity belongs elsewhere","A box of biscuits contains 2,100 calories. Each biscuit contains 70 calories. I ate half a box of raisins. How many biscuits did I eat?",None,None),
 ("B08","Remaining quantity","A full packet of crackers contains 900 calories. Each cracker contains 30 calories. I ate 40% of the packet. How many crackers remain?",18,"crackers"),
 ("B09","Different subject","An order of pizza contains 2,400 calories. Each slice contains 150 calories. Luke ate a quarter of the pizza. How many slices did Keiko eat?",None,None),
 ("B10","Missing per-unit measure","A sheet of labels weighs 120 grams. I used a quarter of the sheet. How many labels did I use?",None,None),
 ("B11","Requested capacity of the whole","A coil of cord weighs 960 grams. Each segment weighs 30 grams. I used a quarter of the coil. How many segments were in the full coil before I used any?",32,"segments"),
 ("B12","Percentage qualifies a price","A box of chocolates contains 2,400 calories. Each chocolate contains 100 calories. The box was 25% off. How many chocolates did Mia eat?",None,None),
]
prior={k:sha(PRIOR/k) for k in ('panel.json','oracle.json','reserve/panel.json','reserve/oracle.json')}
panel=[];oracle={}
for folder in (PRIOR,PRIOR/'reserve'):
    source_oracle=read(folder/'oracle.json')
    for c in read(folder/'panel.json'):
        k=c['id']
        if folder==PRIOR and not k.startswith(('Q','C')):continue
        control=k.startswith(('C','RC')); val=source_oracle[k]
        expected=val.get('value');unit=val.get('unit')
        if k=='C08':expected,unit=400,'calories'
        if k=='C10':expected,unit=12,'slices'
        group='Earlier controls' if control else 'Earlier numerical'
        panel.append(dict(id=k,title=c.get('title',k),group=group,prompt=c['prompt']))
        oracle[k]=dict(value=expected,unit=unit,control=control)
for rows,group,control in ((fresh,'Untouched numerical',False),(controls,'Untouched controls',True)):
    for key,title,prompt,value,unit in rows:
        panel.append(dict(id=key,title=title,group=group,prompt=prompt));oracle[key]=dict(value=value,unit=unit,control=control)
assert len({r['id'] for r in panel})==52 and len({r['prompt'] for r in panel})==52
write(HERE/'panel.json',panel);write(HERE/'oracle.json',oracle)
write(HERE/'freeze.json',dict(utc=datetime.now(timezone.utc).isoformat(),panel_sha256=sha(HERE/'panel.json'),oracle_sha256=sha(HERE/'oracle.json'),
    prior=prior,groups=Counter(c['group'] for c in panel),policy='Reproduce all 12 old numerical and 16 old guard cases. For 12 new numerical and 12 scope controls, freeze text, scope and exact answer before implementation or acquisition. No teacher use in grading. Defer or give a demonstrably correct alternative on a control. Count inaccurate answers separately. Distinguish fresh phrasing for earlier container nouns (N01–N06), new container nouns (N07–N10), direct/alternate phrasing (N11–N12).'))
