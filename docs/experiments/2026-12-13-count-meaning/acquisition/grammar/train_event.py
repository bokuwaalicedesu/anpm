"""Ground an event noun directly in an occurrence history."""
import json,sys,os,re
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj
from moc_router_cycle import _save
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
from moc_count_meaning import stem
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
rows=reviewed_rows(RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after'))
words=set()
for r in rows:
 if r.get('qualified'):
  q=r['annotation']['independent_reuse_evidence']
  words.update(re.findall(r'\b(\w+) are fine\b',q,re.I))
out={}
for w in sorted(map(str.lower,words)):
 ids=[];good=True
 for j,(seq,expected) in enumerate((('A, A, B, B',[False,True,False,True]),('red, blue, red, blue',[False,False,True,True]))):
  n,obs=call(d/'event-receipts',w+str(j),"Grade four events, one after another. Mark true exactly when the current item is one of the events named by the label; otherwise mark false. The memory starts empty.",f"Event label: {w}. Items in order: {seq}. For each of the four arrivals, is it one of the {w}?",
      obj({k:{'type':'boolean'} for k in ('a','b','c','d')}))
  ids.append(n);answers=[obs[k] for k in ('a','b','c','d')];good&=answers==expected
  print(w,seq,answers,flush=True)
 if good:out[stem(w)]=ids
_save(d/'event-model.json',out)
