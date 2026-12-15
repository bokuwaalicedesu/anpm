from pathlib import Path
import os,socket,sys,json,tempfile,shutil
from time import perf_counter
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_admission import ram_admission_store
from moc_router_cycle import _save
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
calls=[]
def audit(e,a):
    if e=="socket.connect" and a[0].family in (socket.AF_INET,socket.AF_INET6):
        calls.append(str(a[1]));raise RuntimeError("Teacher contact")
sys.addaudithook(audit)
os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="manual")
TEACHER_BLOCKED.set(True)
q=json.loads((d/'lessons/H05.json').read_bytes())['source']
r=[]
with tempfile.TemporaryDirectory() as t:
    path=Path(t)/'store';shutil.copytree(Path.home()/'.local/state/anpm/pathways',path);profile=ram_admission_store(path)
    os.environ['ANPM_CHECKPOINT_DIR']=str(path)
    for name,source,reply,expected in (('original',q,'yes','121'),('new count',q.replace('eleven symbols','five symbols'),'yes','25'),
                                       ('negative',q,'no',None),('qualified reply',q,'yes, except the last one',None),
                                       ('other question',q,'what is RAM?',None),
                                       ('wrong number of fields',q.replace('two mandatory','five mandatory'),'yes',None),
                                       ('unrelated entity',q.replace('Both wheels','Two nearby unrelated clocks'),'yes',None)):
        convo=InventoryConversation()
        for msg in (source,reply):
            t=perf_counter()
            o=ask_moc(msg,admissions_path=profile,grounded=True,conversation=convo,save=False)
            elapsed=(perf_counter()-t)*1000
            r.append(dict(case=name,prompt=msg,answer=o.get('answer'),variant=o.get('variant'),route=o.get('route'),route_kind=o.get('route_kind'),
                          handoff=o.get('clarified_count'),positions=(o.get('prompt_rows'),o.get('decode_rows')),elapsed_ms=elapsed))
        if expected is not None:assert r[-1]['answer']==expected,r[-1]
        else:assert not str(r[-1]['answer']).isdigit(),r[-1]
        if name in ('original','new count','negative'):assert r[-2]['variant']=='learned_count_clarification'
        if name=='negative':assert r[-1]['variant']=='unbound_count_positions'
        print(name,r[-2]['variant'],r[-1]['answer'],flush=True)
_save(d/'badge-offline.json',dict(calls=calls,results=r))
