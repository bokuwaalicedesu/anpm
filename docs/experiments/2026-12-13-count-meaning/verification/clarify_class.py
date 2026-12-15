import json,os,socket
from pathlib import Path
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions
from inkling import save_report
here=Path(__file__).resolve().parent
if os.readlink('/proc/self/ns/net')==os.getenv('PARENT_NET') or socket.if_nameindex()!=[(1,'lo')]:raise RuntimeError('Network must be disconnected')
os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off')
TEACHER_BLOCKED.set(True)
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
q=json.loads((here.parent/'acquisition/lessons/H08.json').read_bytes())['source']
rows=[]
for follow,expected in [('6 distinct colors','36'),('seven','49'),('1','1'),('8',None),('6, but no repeated colors',None)]:
    conv=InventoryConversation()
    a,b=[ask_moc(p,grounded=True,admissions_path=store,conversation=conv,save=False) for p in (q,follow)]
    rows.append(dict(follow=follow,question=a['answer'],initial_route=a['route'],answer=b.get('answer'),result=b.get('variant'),
        clarification=b.get('clarified_count'),expected=expected,wall_ms=b.get('elapsed_ms'),prompt_positions=b.get('prompt_rows'),decode_positions=b.get('decode_rows')))
conv=InventoryConversation()
chain=[]
for t in (q,"8","6 distinct colors"):
    trace=ask_moc(t,grounded=True,admissions_path=store,conversation=conv,save=False)
    chain.append(dict(prompt=t,route=trace['route'],answer=trace.get('answer'),elapsed_ms=trace.get('elapsed_ms'),prompt_positions=trace.get('prompt_rows'),decode_positions=trace.get('decode_rows')))
assert all(c['route']=='moc' for c in chain) and 'outside' in chain[1]['answer'] and chain[-1]['answer']=='36'
save_report(here/'class-clarification-offline.json',dict(rows=rows,corrected_reply=chain))
for r in rows:print(r)
assert all(r['initial_route']=='moc' and (r['answer']==r['expected'] if r['expected'] else not r['clarification']) for r in rows)
