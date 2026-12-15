from pathlib import Path
import os,sys,re,json
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj
from moc_count_meaning import stem
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from math import perm
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
rows=reviewed_rows(RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after'))
events=set()
for row in rows:
 if row.get('qualified'):events.update(re.findall(r'\b(\w+) are fine\b',row['annotation']['independent_reuse_evidence'],re.I))
out={}
for w in sorted(map(str.lower,events)):
 sts=[];ids=[]
 for n,m in [(3,2),(4,2)]:
  for f,truth in [('allowed',n**m),('forbidden',perm(n,m))]:
   q=f"An ordered lock code is made of exactly {m} digits. For each digit select one of {n} available values. {w.capitalize()} are {f}. How many different complete codes are there?"
   ref,y=call(d/'event-receipts','counts-'+w+'-'+str(n)+'-'+f,'Solve the original math question exactly. Return only its count.',q,obj({'count':{'type':'integer'}}))
   ids.append(ref);sts.append(y['count']==truth);print(w,n,f,y,truth,flush=True)
 if all(sts):out[stem(w)]=ids
_save(d/'event-counts.json',out)
