"""Evaluate transfer of change and permission predicates on two abstract objects and opposing clauses."""
from pathlib import Path
import os,sys,hashlib,json,re,tarfile
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_router_cycle import _save
from moc_count_meaning import stem
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
# Candidate predicates taken from WordNet synsets of generic semantic primitives.
# The grader must handle the ordinary contraposition and reject explicit counterexamples.
lexemes={}
with tarfile.open('/tmp/anpm-count-scope-wordnet/wordnet3.tar.gz') as archive:
 for kind,seeds in [('verb',{'cause','produce','create'}),('adj',{'different','distinct','permissible','permitted'})]:
  for line in archive.extractfile('dict/data.'+kind).read().decode('ascii').splitlines():
   if not line[:1].isdigit():continue
   a=line.split('|',1)[0].split();w=set(a[4:4+2*int(a[3],16):2])
   if not w&seeds:continue
   for seed in (w&seeds):lexemes.setdefault(seed,set()).update(x for x in w if re.fullmatch('[a-z]+',x))
def third(w):
 if w.endswith(('s','sh','ch','x','o')):return w+'es'
 return w[:-1]+'ies' if w.endswith('y') and w[-2] not in 'aeiou' else w+'s'
frames={'cause':('Interchanging the beads {v} a different bracelet.','Reversing the order of voices {v} a different recording.',
                 'Does the sentence assert that this permutation yields a distinguishable completed object?','preserves',sorted(set.union(*(lexemes.get(s,set()) for s in ('cause','produce','create')))),third),
        'different':('A permutation produces a {v} object.','Swapping two values gives a {v} outcome.',
                    'Does this say the resulting object is distinguishable from the original?','identical',sorted(lexemes['different']|lexemes['distinct']),lambda w:w),
        'permit':('Repeated entries are {v}.','Reusing an item is {v}.',
                   'Does this explicitly permit using the same option again?','prohibited',sorted(lexemes.get('permissible',set())|lexemes.get('permitted',set())|{'allowed','fine'}),lambda w:w)}
out={};base=d/'operator-challenges';base.mkdir(exist_ok=True)
for k,(a,b,goal,neg,words,inflect) in frames.items():
 kept={}
 for offset in range(0,len(words),8):
  group=words[offset:offset+8];keep=set(group);ids=[]
  for j,frame in enumerate((a,b)):
   pairs=[(w,inflect(w)) for w in group];pairs.insert((offset+j)%len(pairs),(neg,neg))
   if j:pairs=pairs[::-1]
   tasks={f"r{i}":frame.format(v=v) for i,(_,v) in enumerate(pairs)}
   id_,r=call(base,f"{k}-{offset}-{j}","Judge each sentence individually; false if ungrammatical or unclear. "+goal,
              json.dumps(tasks),obj({u:{"type":"boolean"} for u in tasks}));ids.append(id_)
   if any(r[f"r{i}"] for i,(w,_) in enumerate(pairs) if w==neg):keep.clear()
   keep.intersection_update(w for i,(w,_) in enumerate(pairs) if r[f"r{i}"])
  for w in keep:kept[stem(inflect(w))]=ids
 out[k]=kept;_save(d/'change-operators.json',out);print(k,sorted(kept),flush=True)
