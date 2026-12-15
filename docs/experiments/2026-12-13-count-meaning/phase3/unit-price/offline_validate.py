"""Replay the approved source and manipulations through the default foreground in a disconnected namespace."""
from pathlib import Path
import sys,json,re,os,socket,tempfile
from time import perf_counter
from hashlib import sha256
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_ram import RamAdmissions
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_router_cycle import _save
from moc_conversation import InventoryConversation
from moc_receipt_equation import handle,contract
from lift import rebind
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="manual");TEACHER_BLOCKED.set(True)
r=json.loads((d.parent/'113-120/batch/row-117.json').read_bytes())
s=RamAdmissions(d/os.getenv('QUALIFY_STORE','release-store'));q=r['prompt'];changed=rebind(q,[12,8,'4.25','112.12'])
rows=[
 ('source',q,1050),('unseen price and amounts',changed,764),
 ('named goal',changed.replace('What is the value of unknown variable x?','How much does each geography book cost?'),764),
 ('asked for wrong type',changed.replace('What is the value of unknown variable x?','How much do all geography books cost?'),None),
 ('asked for known item',changed.replace('What is the value of unknown variable x?','How much does each English book cost?'),None),
 ('duplicate item',re.sub('geography','English',changed,flags=re.I),None),('unseen unit type',changed.replace('geography book costs','geography box costs'),None),
 ('added fee',changed.replace('amount of this order','amount after a fee'),None),('zero divisor',rebind(q,[12,0,'4.25',113]),None),
 ('negative unit price',rebind(q,[48,8,'4.25',113]),None),('fractional cents',rebind(q,[1,3,'2.00',10]),None),
 ('fractional item count',rebind(q,['12.5',8,'4.00',114]),None)]
out=[]
for name,txt,want in rows:
 start=perf_counter()
 if '--foreground' in sys.argv:
    v=ask_moc(txt,admissions_path=s,grounded=True,save=False,conversation=InventoryConversation())
    program=v.get('variant');a=v.get('answer');route=v.get('route')
    found=int(a.removeprefix('$').replace('.','')) if program=='learned_two_item_receipt' and a else None
 else:
    result={};hit=handle(txt,s,result,lambda *x:None,lambda *a,**k:None);a=result.get('answer')
    found=int(a.removeprefix('$').replace('.','')) if hit else None;program=result.get('variant');route=result.get('route')
 out.append(dict(name=name,prompt=txt,expected_cents=want,observed_cents=found,correct=want==found,ms=(perf_counter()-start)*1000,variant=program,route=route))
_save(d/('foreground-qualification.json' if '--foreground' in sys.argv else 'disconnected-qualification.json'),out)
print([(r['name'],r['observed_cents'],round(r['ms'],3)) for r in out],flush=True)
assert all(r['correct'] for r in out)
