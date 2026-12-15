from pathlib import Path
import json,sys,os,socket
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from lift import rebind
from ports import compile_frame,interpret
from moc_router_cycle import _save
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
r=json.loads((d.parent/'113-120/batch/row-117.json').read_bytes());s=json.loads((d/'pilot.json').read_bytes())
q=r['prompt'];frame=compile_frame(q,s['source_grounding'],bytes.fromhex(s['plan']['program']),'x')
assert frame
changed=rebind(q,[12,8,'4.25',113])
guards=[
 changed.replace('and 8 geography','and geography'),
 changed.replace('The amount','Including a handling fee, the amount'),
 changed.replace('35 geography','35 French').replace('8 geography','8 French'),
 changed.replace('geography book costs $x','English book costs $x'),
 changed.replace('8 geography textbooks','8 English textbooks'),
 rebind(q,[12,0,'4.25',113]),rebind(q,[48,8,'4.25',113]),
 rebind(q,[1,3,'2.00',10]),rebind(q,['12.5',8,'4.00',114]),
 changed.replace('The amount of this order','The amount after tax on this order')]
out=[]
for p in sorted((d/'language-native').glob('*-grade.json')):
 v=json.loads(p.read_bytes());got=interpret(frame,v['prompt']);out.append(dict(label=p.stem,expected=v['cents'],observed=got,correct=got is not None and got==v['cents']))
for n,x in enumerate(guards):out.append(dict(label='restriction-'+str(n),expected=None,observed=interpret(frame,x),correct=interpret(frame,x) is None))
_save(d/'language-check.json',dict(frame=frame,tests=out))
print(out)
