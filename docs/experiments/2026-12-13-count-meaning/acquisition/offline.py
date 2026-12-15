"""Exercise original sources, changed numbers, restrictions and earlier controls through actual serving."""
from pathlib import Path
import json,os,socket,sys,shutil,tempfile
from time import perf_counter
from hashlib import sha256
here=Path(__file__).resolve().parent
root=here.parents[3]
sys.path.insert(0,str(root/'scripts'))
from moc_admission import ram_admission_store
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_conversation import InventoryConversation
from inkling import save_report
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
contacts=[]
def audit(event,args):
    if event=='socket.connect' and args[0].family in (socket.AF_INET,socket.AF_INET6):
        contacts.append(str(args[1])); raise RuntimeError('Disconnected test attempted teacher contact')
sys.addaudithook(audit)
os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_AUTO_SLEEP='off',ANPM_ROUTER_TEACHING='manual')
TEACHER_BLOCKED.set(True)
records=[]
cases=json.loads((here.parent.parent/'2026-12-13-count-scope/evaluation/panel.json').read_bytes())['rows']
assert sha256((here/'mutations.json').read_bytes()).hexdigest()==json.loads((here/'mutation-fingerprint.json').read_bytes())['sha256']
for m in json.loads((here/'mutations.json').read_bytes()):
    cases.append(dict(id=m['source']+'-'+m['new'],prompt=m['prompt'],expected=m['expected'],policy='count' if m['roles'] else 'strict defer',group='Changed number' if m['roles'] else 'Incompatible number'))
path,dest=map(Path,sys.argv[1:]); assert not dest.exists()
with tempfile.TemporaryDirectory() as temp:
    copy=Path(temp)/'copy';shutil.copytree(path,copy)
    os.environ['ANPM_CHECKPOINT_DIR']=str(copy)
    store=ram_admission_store(copy)
    for c in cases:
        t=perf_counter()
        r=ask_moc(c['prompt'],admissions_path=store,grounded=True,conversation=InventoryConversation(),save=False)
        elapsed=(perf_counter()-t)*1000
        stages=[x for x in r['stages'] if x.get('name',x.get('stage')) in ('learned_choice_roles','count_scope_nomination','choice_node_2')]
        answer=r.get('answer')
        expected=c['expected'] if c['policy']=='count' else None
        okay=(answer==str(expected)) if expected is not None else (answer is None or r.get('variant')=='learned_count_clarification')
        records.append(dict(id=c['id'],group=c['group'],prompt=c['prompt'],expected=expected,answer=answer,correct=okay,
                            route=r['route'],variant=r.get('variant'),ms=elapsed,prompt_positions=r.get('prompt_rows'),decode_positions=r.get('decode_rows'),proof=stages))
save_report(dest,dict(records=records,contacts=contacts))
from collections import Counter
print(Counter((x['group'],x['correct']) for x in records))
