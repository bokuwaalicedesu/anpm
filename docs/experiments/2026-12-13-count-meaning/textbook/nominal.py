from pathlib import Path
from moc_admission import ram_admission_store
from moc_client import TEACHER_BLOCKED,ask_moc
from inkling import save_report
import os,socket
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
TEACHER_BLOCKED.set(True)
store=ram_admission_store(Path.home()/'.local/state/anpm/pathways')
results=[]
for p,want in (("How many ordered pairs over {F,M,R} are there?",9),
               ("How many ordered pairs over {F,M,R} are there if the entries cannot repeat?",None),
               ("How many triples over an alphabet of four symbols are possible?",64),
               ("How many sequences of length 3 can I make from {0,2,5} if repetition is allowed?",27),
               ("How many triples over {W,Q,P} are possible? Only count outcomes with matching end entries.",None)):
    r=ask_moc(p,grounded=True,admissions_path=store,save=False)
    results.append({"prompt":p,"expected":want,"answer":r.get("answer"),"route":r.get("route"),"bindings":r.get("router_binding"),"reason":r.get("reason")})
print([(r["route"],r["answer"]) for r in results])
save_report(Path(__file__).with_name("nominal-offline.json"),results)
assert all((r['route']=='moc' and r['answer']==str(r['expected'])) if r['expected'] is not None else r['route']!='moc' for r in results)
