"""Evaluate complete requests through the same disconnected conversation entry point as the desktop."""
from pathlib import Path
import sys,os,socket,json
from time import perf_counter
H=Path(__file__).resolve().parent; ROOT=H.parents[5]
sys.path.insert(0,str(ROOT/'scripts'))
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_admission import ram_admission_store
from moc_conversation import InventoryConversation
assert socket.if_nameindex()==[(1,'lo')] and os.environ['PARENT_NET']!=os.readlink('/proc/self/ns/net')
os.environ.update(ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off',ANPM_TEACHER_ADAPTER='disconnected')
TEACHER_BLOCKED.set(True)
attempts=[]
def audit(event,args):
    if event=='socket.connect' and args[0].family in (socket.AF_INET,socket.AF_INET6):attempts.append(str(args[1])); raise RuntimeError('Network disabled')
sys.addaudithook(audit)
store=ram_admission_store(sys.argv[1]); cases=json.loads((H/'frozen.json').read_bytes())['cases']
if len(sys.argv)>3:
    cases+=json.loads(Path(sys.argv[3]).read_bytes())
result=[]
for case in cases:
    start=perf_counter();r=ask_moc(case['prompt'],admissions_path=store,grounded=True,conversation=InventoryConversation(),save=False)
    ms=(perf_counter()-start)*1000; asked=r.get('variant')=='learned_missing_slot'
    assert not any(c.get('request_id') or c.get('engine_timings') for c in r.get('foreground_teacher_calls',[]))
    if r['route']=='moc':
        assert r.get('prompt_rows')==r.get('decode_rows')==0
    else:
        assert any('teacher is disabled' in str(s.get('details',{}).get('error','')).lower() for s in r['stages']),r.get('reason')
    result.append(dict(case=case,teacher_request_ids=r.get('foreground_teacher_calls'),answer=r.get('answer'),route=r['route'],variant=r.get('variant'),ms=ms,
        teacher_positions=[r.get('prompt_rows'),r.get('decode_rows')],stage=next((s for s in r['stages'] if s['name']=='clarify_missing_slot'),None),correct=asked==(case['expected']=='asks which city')))
p=Path(sys.argv[2]); assert not p.exists() and not attempts; p.write_text(json.dumps(result,indent=2)+'\n')
print([(s['case']['id'],s['route'],s['correct']) for s in result])
