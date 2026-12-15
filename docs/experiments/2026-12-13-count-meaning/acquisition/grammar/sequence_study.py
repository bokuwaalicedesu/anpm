"""Offline, source-excluded sequence/appearance relation study. This file does not participate in serving."""
from pathlib import Path
import sys,re,json,tarfile
from functools import lru_cache
from hashlib import sha256
d=Path(__file__).resolve().parent;root=d.parents[4];sys.path.insert(0,str(root/'scripts'));sys.path.insert(0,str(root/'research/scene-renderer'))
from moc_count_scope_teacher import reviewed_rows,VERSION
from moc_count_meaning import stem,concrete_words
from moc_count_scope import lemma
from moc_choice_role_forms import number_spans
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from scene_binding import COLORS
from moc_repeated_choices import Dimensions
SEM=json.loads((d/'finite-model.json').read_bytes()); OPS=json.loads((d/'frequency.json').read_bytes())
ORIG=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after')
TR=reviewed_rows(ORIG)
# Obtain a learned sequence-as-output relation carrying order, slots and a
# quantifier. A negative source supplies no positive relation through a substring.
seqheads={};occ={};permitted={}
for r in TR:
 if not r['qualified']:continue
 a=r['annotation'];size=a['slots'];value=a["ordered_evidence"]
 for i in number_spans(value):
    if i['value']!=size:continue
    m=re.search(r'(\w+)\s+of\s*$',value[:i['start']])
    if m:seqheads[stem(m[1])]=r['label_id']
 w=re.findall(r'\bcan (\w+) again\b',a['independent_reuse_evidence'],re.I)
 for word in w:occ[stem(word)]=r['label_id']
 for term in re.findall(r'(\w+) are fine',a['independent_reuse_evidence'],re.I):permitted[stem(term)]=r['label_id']
# WordNet is used only as a lexical relationship and for morphological inflection.
# All numerical and scope predicates still need their own execution evidence.
NOUN=Path('/tmp/anpm-count-scope-wordnet/data.noun')
@lru_cache(maxsize=1)
def relationships():
 records={};by={}
 for row in NOUN.read_text(encoding='ascii').splitlines():
  if not row[:1].isdigit():continue
  data=row.split(' | ',1)[0].split();i=4+int(data[3],16)*2;n=int(data[i]);ptr=data[i+1:i+1+4*n]
  ws=set(data[4:i:2]);par={ptr[k+1] for k in range(0,len(ptr),4) if ptr[k] in ('@','@i')};records[data[0]]=(ws,par)
  for w in ws:
   if w.isalpha():by.setdefault(w,set()).add(data[0])
 return records,by

def family(child,parent):
 if child==parent:return True
 rows,names=relationships()
 nodes=names.get(child,set())
 # Co-reference through a uniquely documented compound-hypernym. Suffix
 # resemblance on its own never licenses an operand link.
 return child.endswith(parent) and any(parent in rows[up][0] for n in nodes for up in rows[n][1])

def attributes(w):
 return ([COLORS[x] for x in w] if len(w)>=2 and all(x in COLORS for x in w) else None)

def numeral(phrase):
 ns=number_spans(phrase)
 return ns[0]['value'] if len(ns)==1 and (ns[0]['start'],ns[0]['end'])==(0,len(phrase)) else None

def normalized(word):
 # Recover transparent participles from the ledger of attested verbs.
 base=stem(word)
 if base in SEM['question']:return base
 if word.endswith('n') and word[:-1] in SEM['question']:return word[:-1]
 return base

@lru_cache(maxsize=1)
def index():
 x={lemma(k):v for k,v in SEM['question'].items()};return x

def interpret(prompt):
 if len(prompt)>515 or not prompt.endswith('?'):return None
 bodies=[s.strip().rstrip('?').lower() for s in re.split(r'[.;]',prompt) if s.strip()]
 if len(bodies)!=4:return None
 first,assignment,rule,query=bodies
 # Recognize the question as asking for a count of the same complete sequence.
 qm=re.fullmatch(r'how many (\w+) (?:can be (\w+)|are there)',query)
 if not qm:return None
 outcome=stem(qm[1])
 if outcome not in seqheads:return None
 if qm[2] and normalized(qm[2]) not in index():return None
 seqparts=re.search(r'\b(\w+) of ([a-z0-9]+) ([a-z]+)\b',first)
 if not seqparts or stem(seqparts[1])!=outcome:return None
 s=numeral(seqparts[2]);slot=lemma(seqparts[3]);before=first[:seqparts.start()].strip();after=first[seqparts.end():].strip()
 if not s or not 1<=s<=16:return None
 # An explicit subject and output verb or a command can introduce the same
 # sequence. All material outside that relation requires its own binding.
 actor=re.fullmatch(r'(?:a|an|the) ([a-z]+) ([a-z]+) (?:a|an|the)',before)
 cmd=re.fullmatch(r'(?:for (?:a|an) ([a-z]+), )?([a-z]+) (?:a|an|the)',before)
 if actor:
   if stem(actor[1]) not in concrete_words()['concrete'] or normalized(actor[2]) not in index():return None
 elif cmd:
   terms=json.loads((d/'generator-operators.json').read_bytes()) if (d/'generator-operators.json').exists() else {}
   if cmd[2] not in terms.get("verbs",{}):return None
   if cmd[1] and cmd[1] not in terms.get("background",{}):return None
 else:return None
 c=None;scope=None;alphabet=[];source=None
 distinct=bool(after);unit=''
 if after:
   place=re.fullmatch(r'on (?:a|an|the) ([a-z]+) with ([a-z0-9]+) ([a-z]+)',after)
   if not place or stem(place[1]) not in concrete_words()['concrete']:return None
   c=numeral(place[2]);unit=lemma(place[3])
   if not c or not 2<=c<=32:return None
   available=re.fullmatch(r'any ([a-z]+) can be ([a-z]+) (?:on|at|in) (?:each|every) ([a-z]+)',assignment)
   if not available or lemma(available[1])!=unit or not family(slot,lemma(available[3])):return None
   args=SEM['select']
   # The same usage verb is positively witnessed on older independent
   # assignment evidence (a permitted re-use) and its sense here is bounded
   # by both quantifiers and the actual value and recipient argument types.
   support=next((r for r in TR if r['qualified'] and re.search(r'\b'+re.escape(available[2])+r'\b',r['annotation']['independent_reuse_evidence'],re.I)),None)
   if support is None:
    learned=json.loads((d.parents[1]/'transfer/lexicon/verified.json').read_bytes())['repeat']
    use_proof=next((sig for expr,sig in learned if re.fullmatch(r'(?:can|may) be '+available[2]+r' again',expr)),None)
   else:use_proof=support["label_id"]
   if not use_proof:return None
   phrase=re.fullmatch(r'([a-z]+) (?:is|are) ([a-z]+)',rule)
   if not phrase or phrase[2] not in OPS['permission']:return None
   names=json.loads((d/'generator-operators.json').read_bytes()) if (d/'generator-operators.json').exists() else {}
   if phrase[1] not in names.get("repeat",{}):return None
   scope=OPS['permission'][phrase[2]];source=use_proof
 else:
   am=re.fullmatch(r'(?:each|every) ([a-z]+) (?:is|was) ([a-z]+) to (.+)',assignment)
   if not am or lemma(am[1])!=slot or am[2] not in OPS['selection']:return None
   alphabet=[v.strip() for v in re.split(r'\s*,\s*|\s+or\s+',am[3])]
   if ' or ' not in am[3] or any(not v or not v.isalpha() for v in alphabet):return None
   data=attributes(alphabet)
   if not data or len(data)!=len(set(data)):return None
   c=len(data)
   ru=re.fullmatch(r'(?:a |an |the )?(?:given |single )?([a-z]+) (?:can|may) ([a-z]+) (.+)',rule)
   if not ru or ru[1] not in ('color','colour') or stem(ru[2]) not in occ or ru[3] not in OPS['frequency']:return None
   scope=OPS['frequency'][ru[3]];source=OPS['selection'][am[2]]
 return (c,s),dict(order=seqheads[outcome],assignment=source,availability=scope,color_keys=alphabet)

if __name__=='__main__':
 panel=json.loads((d.parents[1]/'evaluation/reserve/panel.json').read_bytes())['rows']
 main=json.loads((d.parents[1]/'evaluation/panel.json').read_bytes())['rows']
 extra=json.loads((d.parents[1]/'verification/constraints/veto.json').read_bytes())
 cases=[*panel,*main,*[dict(r,id='mut-'+str(i)) for i,r in enumerate(extra)]]
 out=[]
 for ex in cases:
  res=interpret(ex['prompt'])
  out.append(dict(id=ex['id'],pair=list(res[0]) if res else None,proof=res[1] if res else None,expected=[ex['choices'],ex['slots']] if ex.get('policy')=='count' else None))
 _save(d/'sequence-audit.json',out)
 print('ordered',seqheads,'occ',occ,'matches',[(r['id'],r['pair']) for r in out if r['pair']])
