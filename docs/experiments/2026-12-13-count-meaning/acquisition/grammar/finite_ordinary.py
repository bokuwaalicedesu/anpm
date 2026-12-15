import json,sys,shutil,os,tempfile,socket
from pathlib import Path
from time import perf_counter
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_admission import ram_admission_store
from moc_router_cycle import _save
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
calls=[]
def on(event,args):
    if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
        calls.append(str(args[1]));raise RuntimeError('External socket')
sys.addaudithook(on)
os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="manual")
TEACHER_BLOCKED.set(True)
panel=json.loads((d.parents[1]/'evaluation/panel.json').read_bytes())['rows']
controls=json.loads((d.parents[1]/'verification/constraints/veto.json').read_bytes())
checks={"post-score J12":[dict(text=x['prompt'],expected=[x['choices'],x['slots']]) for x in panel if x['id']=='J12'],
        "opened V controls":[dict(text=x['prompt'],expected=None) for x in panel if x['id'].startswith('V')],
        "whole-source constraints":[dict(text=x.get('prompt',x.get('q')),expected=None) for x in controls],
        "finite interventions":[dict(text=x['q'],expected=x['expected']) for x in json.loads((d/'finite-controls.json').read_bytes())]}
result=[]
with tempfile.TemporaryDirectory() as t:
    path=Path(t)/'store';shutil.copytree(Path.home()/'.local/state/anpm/pathways',path);s=ram_admission_store(path);os.environ['ANPM_CHECKPOINT_DIR']=str(path)
    for group,ls in checks.items():
        if group in ('teacher negatives','boundary','teacher evidence'):continue
        for ex in ls:
            start=perf_counter();r=ask_moc(ex['text'],admissions_path=s,conversation=InventoryConversation(),grounded=True,save=False)
            v=ex['expected'];answer=r.get("answer");predicted=str(v[0]**v[1]) if v else None
            proof=[a for a in r['stages'] if a["name"] in ("learned_choice_roles","choice_node_2","count_scope_nomination")]
            result.append(dict(group=group,prompt=ex['text'],answer=answer,expected=predicted,variant=r.get('variant'),route=r['route'],proof=proof,
                               correct=answer==predicted if v else not str(answer).isdigit(),elapsed_ms=(perf_counter()-start)*1000))
_save(d/'finite-ordinary.json',dict(results=result,contacts=calls))
from collections import Counter
print(Counter((r['group'],r['correct']) for r in result))
