"""Learn categorical order and reuse predicates via finite counterfactual outcomes."""
from pathlib import Path
import sys,os,json
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
from moc_count_meaning import stem
from moc_router_cycle import _save
from moc_connected_teacher import teacher_configuration
from hashlib import sha256
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
source=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after')
import re
rows=reviewed_rows(source)
# Use properties already named in this teacher's training examples. No evaluation words enter discovery.
attr=set();permissions=set();events=set();outs=set()
for r in rows:
 if not r['qualified']:continue
 a=r['annotation'];q=r['prompt']
 attr.update(re.findall(r'\b(?:same|different|distinct|identical|other)\b',a['ordered_evidence']+' '+a['total_count_evidence'],re.I))
 use=a['independent_reuse_evidence'].lower()
 permissions.update(re.findall(r'\b(?:are|is) ([a-z]+)',use))
 events.update(re.findall(r'\b([a-z]+) (?:are|is) (?:fine|allowed|permitted)',use))
 events.update(re.findall(r'\bmay ([a-z]+)\b',use))
 n=r.get('names',{}).get('outcomes_noun','')
 if len(n.split())==1:outs.add(n)
base=d/'finite-operator-receipts';base.mkdir(exist_ok=True)
out={}
for name,values in [('different',attr),('permit',permissions),('repeat',events)]:
 accepted={}
 for raw in sorted(w.lower() for w in values):
  if name=='different':
   tasks=[("A pair changes from AB to BA. The observer says the two recordings are "+raw+". Does the recorder treat these two outputs as different?","YES"),
          ("Both recordings are the same exact recording X. Is it accurate to call them "+raw+" outputs?","NO")]
  elif name=='permit':
   tasks=[("Rule: Repeats are "+raw+". If I have chosen A, may I choose A again?","YES"),
          ("Rule: Repeats are "+raw+". Does this rule prohibit selecting A twice?","NO")]
  else:
   tasks=[("Is selecting A a second time an instance of what '"+raw+"' means in a counting puzzle?", "YES"),
          ("Is selecting A for the first and only time an instance of what '"+raw+"' means in a counting puzzle?", "NO")]
  check=[]
  for j,(q,truth) in enumerate(tasks):
   i,res=call(base,name+'-'+raw+'-'+str(j),'Answer this individual semantics check. Return UNKNOWN if the facts are insufficient or the quoted wording does not have the requested meaning.',q,
          obj({'reply':{'type':'string','enum':['UNKNOWN','NO','YES'] if j==0 else ['YES','NO','UNKNOWN']}}))
   check.append((i,res['reply'],truth))
  if all(ans==truth for i,ans,truth in check):accepted[stem(raw)]=[i for i,_,_ in check]
 out[name]=accepted;_save(d/'finite-operators.json',out);print(name,sorted(accepted),flush=True)
