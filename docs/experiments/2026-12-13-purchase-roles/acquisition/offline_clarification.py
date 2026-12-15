"""Run the actual desktop request/Conversation entry with all teacher calls disabled."""
from pathlib import Path
from time import perf_counter_ns
import json
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_router_text import PROBING
from moc_router_cycle import _save
d=Path(__file__).resolve().parent
obs=json.loads(next((d/'work').glob('*/referent-review.json')).with_name('observations.json').read_bytes())
q=obs['prompt']
price=obs['ports']['total']
cases=[('affirm_original',[q,'yes']),('affirm_changed',[q.replace(price,'$64'),'Yes.']),
       ('charge_only_then_subtotal',[q,'No.','$64']),('same_fee_other_subtotal',[q,'No.','58 dollars'])]
lessons=next((d/'work').glob('*/scope-contrast/short-customer-answers.json'))
words=json.loads(lessons.read_bytes())['native']['structured']
cases.append(('natural_charge_only',[q,words['first'],'$64']))
alt=q.replace(obs['ports']['known_quantity'],'Five').replace(price,'$65')
cases.append(('changed_item_counts_and_charge',[alt,words['second'],'$65']))
report=[]
token=PROBING.set(True)
try:
 for label,turns in cases:
    c=InventoryConversation();rows=[]
    for i,p in enumerate(turns):
        start=perf_counter_ns();r=ask_moc(p,conversation=c,save=False)
        rows.append(dict(turn=i+1,prompt=p,answer=r['answer'],route=r['route'],kind=r.get('route_kind'),
               native_calls=r.get('foreground_teacher_calls'),positions=[r['prompt_rows'],r['decode_rows']],
               contracts=r.get('purchase_scope'),wall_ms=(perf_counter_ns()-start)/1e6))
    report.append(dict(case=label,turns=rows));_save(d/'offline-clarification.json',report)
    print(label, [(r['answer'],r['positions']) for r in rows])
finally:PROBING.reset(token)
assert [x['turns'][-1]['answer'] for x in report]==['$5.00','$6.00','$6.00','$5.00','$6.00','$5.00']
assert all(r['route']=='moc' and r['native_calls']==[] for x in report for r in x['turns'])
