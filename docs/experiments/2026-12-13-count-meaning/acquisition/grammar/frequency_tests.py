"""Cross general quantifiers, membership history and permitted repetitions with concrete small outputs."""
import hashlib,json,os,sys,re
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_count_scope_teacher import reviewed_rows,_receipt_role_records
from moc_ram import RamAdmissions
from moc_router_cycle import _save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after')
rows=reviewed_rows(store);lex={'frequency':{},'permission':{},'selection':{}};base=d/'frequency-receipts';base.mkdir(exist_ok=True)
# Form a quantificational noun phrase from ordinary mathematical terms the
# configured teacher used. An external semantic condition still has to verify.
words=' '.join(r['prompt'].lower() for r in rows if r['qualified'])
def corpus(tag):return bool(re.search(r'\b'+tag+r'\b',words))
freq={a+' '+b+' of '+c for a in ('any','some') for b in ('number','amount') for c in ('times','occurrences')
      if corpus(a) and (corpus(b) or b=='number') and (corpus(c) or c=='times')}
positive=json.loads((d/'occurrence-receipts/permission-options.json').read_bytes())['native']['structured']
select=set()
for r in _receipt_role_records(store):select.update(re.findall(r'\bis (?:independently )?(\w+) to\b',r['prompt'],re.I))
for kind,values in [('frequency',freq),('permission',set(positive.values())),('selection',select)]:
 for w in sorted(values):
  if kind=='frequency':
   text="Each label may occur "+w+"."
  elif kind=='permission':
   text="Repetitions are "+w+"."
  else:
   text="Each position is "+w+" to a label."
  proof=[];ok=True
  for j,(choices,slots) in enumerate(((2,3),(3,2))):
   all_labels=', '.join('ABC'[:choices]) 
   if kind=='selection':
    q=f"An ordered report contains {slots} positions. The labels are {all_labels}. "+text+" Use the whole set of labels freely every time. How many complete reports?"
   else:
    q=f"An ordered report contains {slots} positions. Fill each with one of {choices} labels. "+text+" How many complete reports?"
   key=hashlib.sha256(q.encode()).hexdigest()
   i,v=call(base,key,'Solve the word problem; return the count or -1 if information is missing.',q,obj({'count':{'type':'integer'}}))
   proof.append(i);ok&=v['count']==choices**slots
  if kind=='frequency':
   q="The rule reads: "+text+" The sequence is finite, has five places and is otherwise unconstrained. Does that exact frequency phrase make five occurrences of A permitted as well as zero occurrences of A? Answer false when the frequency only describes what usually happens or fails to set a permission."
   i,v=call(base,hashlib.sha256(q.encode()).hexdigest(),'Determine whether the rule establishes the permission.',q,obj({'permitted':{'type':'boolean'}}))
   proof.append(i);ok&=v['permitted']
  if kind=='permission':
   for j,(candidate,truth) in enumerate((('A A',False),('A B',True))):
    q=f"Rule: Repetitions are not {w}. The labels available are A and B. Is the completed row [{candidate}] allowed?"
    i,v=call(base,hashlib.sha256(q.encode()).hexdigest(),'Decide whether the specific row satisfies the rule.',q,obj({'allowed':{'type':'boolean'}}))
    proof.append(i);ok&=v['allowed']==truth
  if ok:lex[kind][w]=proof
  _save(d/'frequency.json',lex);print(kind,w,ok,flush=True)
