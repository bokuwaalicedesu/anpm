"""Run the first metered interventions before any record is published."""
from seed import CACHE, HERE
from moc_ram import RamAdmissions
from moc_three_port_calculus import substitute
from moc_three_port_teacher import directory, solve, annotate
import json, os
store=RamAdmissions(CACHE)
assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
q=json.loads((HERE.parent/"194-201/batch/row-194.json").read_text())["prompt"]
_,reply=annotate(directory(store,q),q)
original, other=reply["condition"], reply["opposite"]
if q.count(original)==0:original,other=other,original
assert q.count(original)==1 and q.count(other)==0
counter=q.replace(original,other)
for text in [q,counter]:
 path=directory(store,text)
 path.mkdir(parents=True,exist_ok=True)
 print(annotate(path,text), flush=True)
 variants=[("independent",text)]+[("probe"+str(i), substitute(text,v)) for i,v in enumerate([(8,3,2),(2,3,2),(8,6,2),(8,3,5),(7,7,3),(1,9,4)])]
 for tag,prompt in variants:
  try: print(solve(path,tag,prompt),flush=True)
  except ValueError as e: print(str(e),flush=True)
