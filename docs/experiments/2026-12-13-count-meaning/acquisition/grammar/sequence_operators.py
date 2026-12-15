"""Extend an attested event and task type through WordNet senses; require actual changed answers."""
from pathlib import Path
import os,sys,re,hashlib,tarfile,json
from math import perm
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_ram import RamAdmissions
from moc_count_scope_teacher import reviewed_rows
from moc_router_cycle import _save
from moc_count_meaning import stem
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after')
rows=reviewed_rows(store);subjects=' '.join(r["prompt"].lower() for r in rows if r["qualified"])
roots=json.loads((d/'event-counts.json').read_bytes())
words={'repeat':set(),'verbs':set(),'background':set()}
with tarfile.open('/tmp/anpm-count-scope-wordnet/wordnet3.tar.gz') as t:
 for pos in ('noun','verb'):
  for line in t.extractfile('dict/data.'+pos).read().decode('ascii').splitlines():
   if not line[:1].isdigit():continue
   v=line.split(' | ',1)[0].split();syn=set(v[4:4+2*int(v[3],16):2]);simple={w for w in syn if w.isalpha() and len(w)<14} 
   if pos=='noun':
    if roots.keys()&syn:words['repeat'].update(w+'s' for w in simple)
    if syn&{'lesson','practice','task','problem'}:words['background']|=simple
   elif syn&{'record','write','produce'}:
    words['verbs'].update(w for w in simple if re.search(r'\b'+w+r'(?:s|ed|ing)?\b',subjects))
# Limit to a small representative set per concept, prioritized by a connected
# tutor's independent proposals. No U text is used to rank words.
folder=d/'sequence-operator-receipts';folder.mkdir(exist_ok=True)
out={}
for k,terms in words.items():
 descriptors={'repeat':'plural nouns for repeat selections','verbs':'verbs for making, entering or recording an output sequence','background':'ordinary schoolwork context nouns for a task or demonstration'}
 _,outcome=call(folder,k+'-rank','Select up to six representative, natural terms. Copy them exactly from the candidates. Return a comma-separated list.',
            descriptors[k]+'\n'+', '.join(sorted(terms)),obj({'terms':STRING}))
 sampled=[w.strip() for w in outcome['terms'].lower().split(',') if w.strip() in terms]
 if len(terms)<=9:sampled=list(sorted(terms))
 out[k]={}
 for w in sorted(set(sampled)):
  witness=[];ok=True
  for c,s in ((3,2),(2,3)):
   if k=='repeat':
    body=f"Choose one of {c} marks for each of {s} numbered positions. {w.capitalize()} are allowed."
   elif k=='verbs':
    body=f"{w.capitalize()} a sequence of {s} marks. Choose any one of {c} values per mark, with replacement."
   else:
    body=f"For an {w}, write a sequence of {s} marks. Each mark independently takes one of {c} values."
   q=body+" How many distinct sequences can result?"
   id,x=call(folder,hashlib.sha256(q.encode()).hexdigest(),'Solve the complete problem; return -1 if there is no unique number.',q,obj({'count':{'type':'integer'}}))
   ok&=x['count']==c**s;witness.append(id)
  if k=='repeat':
   for val,truth in [('A A',False),('A B',True)]:
    q=f"Rule: {w} are forbidden. Options A and B. Does the report [{val}] satisfy the rule?"
    id,x=call(folder,hashlib.sha256(q.encode()).hexdigest(),'Judge the concrete candidate under the stated rule.',q,obj({'ok':{'type':'boolean'}}))
    ok&=x['ok']==truth;witness.append(id)
  if ok:out[k][w]=witness
  _save(d/'generator-operators.json',out);print(k,w,ok,flush=True)
