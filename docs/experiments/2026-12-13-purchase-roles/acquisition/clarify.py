import json,sys,os
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[2]/'scripts'))
from moc_receipt_role_teacher import call,obj,STRING,money,observation,ground,check_relationships,_save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
for f in sorted((d/'work').glob('*/referent-review.json')):
 folder=f.parent/'clarification';folder.mkdir(exist_ok=True)
 obs=json.loads((f.parent/'observations.json').read_bytes());q=obs['prompt'];amount=obs['ports']['total']
 form=obs['ports']['total']
 teacher,s=call(folder,'propose','A teacher is explaining ambiguity in a two-product purchase. Write two different possible replacement sentences for the first sentence, each using the exact monetary amount. One must explicitly make the stated sum the total price of all the merchandise; the other must explicitly make it solely the delivery service fee. In the last field give one natural affirmative/negative clarification question asking whether the amount is the total paid for all items. Do not give a solution.',q,obj({'merchandise':STRING,'shipping':STRING,'clarify':STRING}))
 initial,rest=q.split('. ',1)
 records={}
 for mode in ('merchandise','shipping'):
    first=s[mode].strip()
    if form not in first or '?' in first or len(first)>160:continue
    text=first.rstrip('.')+'. '+rest
    case=folder/mode;res=observation(case,text)
    if mode=='merchandise' and res['cents'] is not None:
        g=ground(res);_save(case/'grounded.json',g);ver=check_relationships(g,case)
    records[mode]=res
 report=dict(author=teacher,sentences=s,variants=records)
 _save(folder/'evidence.json',report);print(s,[(k,v['cents']) for k,v in records.items()],flush=True)
