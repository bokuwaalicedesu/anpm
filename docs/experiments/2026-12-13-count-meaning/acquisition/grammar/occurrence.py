"""Acquire unrestricted occurrence phrases from a formal multiplicity specification; certify on changed cardinalities."""
import os,sys,re,json
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_count_scope_teacher import reviewed_rows,_receipt_role_records
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_count_meaning import stem
from math import perm
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
src=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after');rows=reviewed_rows(src)
folder=d/'occurrence-receipts';folder.mkdir(exist_ok=True);keys=[f'v{i}' for i in range(5)];out={}
specs={'frequency':("Complete 'A value can appear ____.' Express unrestricted multiplicity, naturally; use five different short English terms recording frequency, no verbs or punctuation.",
                    "A value can appear {}.",None),
       'permission':("Give five different one-word English adjectives meaning permitted rather than prohibited in the rule of a puzzle.",
                    "Repetitions are {}.","Repetitions are not {}."),
       'selection':("Give five different ordinary past participles that can fill the blank and signal a completed selection: 'Every position is ____ to one of the colors.'",
                    "Every position is {} to one of the colors.",None)}
for label,(system,frame,opposite) in specs.items():
 id,options=call(folder,label+'-options',system,'Write different proposals, one per field.',obj({k:STRING for k in keys}))
 words={v.lower().strip().strip('.') for v in options.values() if re.fullmatch(r'[a-zA-Z ]{2,35}[.]?',v.strip())}
 # Recover the predicate independently from old color-assignment role evidence.
 if label=="selection":
  for r in _receipt_role_records(src):
   m=re.search(r'\bis (?:independently )?(\w+) to\b',r['prompt'])
   if m:words.add(m[1].lower())
 if label=="frequency":
  # Productive quantification: collect words for unbounded quantity, numeric
  # quantity nouns and frequency units separately from number-neutral tutoring.
  _,atoms=call(folder,'multiplicity-parts','Give natural English short expressions for each of three meanings: a free-choice determiner, a noun denoting a numerical quantity, and a plural noun denoting occurrences. Single words only.',
               'Supply all three, in English.',obj({'det':STRING,'quantity':STRING,'occurrence':STRING}))
  if all(re.fullmatch(r'[a-z]+',v.strip()) for v in atoms.values()):
   words.add(f"{atoms['det']} {atoms['quantity']} of {atoms['occurrence']}")
 out[label]={}
 for w in sorted(words):
  evidence=[id];all_ok=True
  for c,s in ((3,2),(2,3)):
   if label=="selection":
    q=f"A recorder has {s} ordered positions. The colors are "+(', '.join(['red','green','blue'][:c]))+". "+frame.format(w)+" Colors may repeat. How many color sequences?"
   else:
    q=f"A recorder has {s} ordered positions, each filled with one of {c} values. "+frame.format(w)+" How many complete results?"
   packed=__import__('hashlib').sha256(q.encode()).hexdigest()[:18]
   tutor,ans=call(folder,packed,'Give the requested integer. Return -1 if the selection is unresolved.',q,obj({'count':{'type':'integer'}}))
   evidence.append(tutor);all_ok&=ans['count']==c**s
  if all_ok and opposite:
   q=f"An ordered pair has two positions, each filled with one of three values. "+opposite.format(w)+" How many complete results?"
   tutor,ans=call(folder,__import__('hashlib').sha256(q.encode()).hexdigest()[:18],'Return the requested integer count.',q,obj({'count':{'type':'integer'}}))
   evidence.append(tutor);all_ok&=ans['count']==6
  if all_ok:out[label][w]=evidence
 _save(d/'occurrence.json',out);print(label,sorted(out[label]),flush=True)
