"""Publish only after the complete transfer operator has passed the opened controls."""
import json,sys,os,zlib
from hashlib import sha256
from base64 import b85encode
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_sequence import VERSION,key,read
from moc_router_cycle import _save
from moc_admission import ram_admission_store
from moc_count_meaning import stem,concrete_words
from moc_count_scope_teacher import reviewed_rows
from moc_repeated_choices import graph,CONTRACT
import sequence_study as experiment
f=json.loads((d/'frequency.json').read_bytes());i=json.loads((d/'generator-operators.json').read_bytes());old=json.loads((d/'finite-model.json').read_bytes())
base=d.parents[1];s=ram_admission_store();guards=json.loads((base/'verification/constraints/veto.json').read_bytes());panel=json.loads((base/'evaluation/reserve/panel.json').read_bytes())['rows']
learned=json.loads((base/'transfer/lexicon/verified.json').read_bytes())['repeat'];import re
use={m[1]:sig for expr,sig in learned if (m:=re.fullmatch(r'(?:can|may) be (\w+) again',expr))}
model=dict(sequence=experiment.seqheads,appear=experiment.occ,emit={w:v for w,v in old["question"].items() if w in concrete_words()["action"]},
           use=use,event=i['repeat'],verb=i['verbs'],background=i['background'],permit=f['permission'],set=f['selection'],frequency=f['frequency'])
ids=sorted({r for family in (model['event'],model['verb'],model['background'],model['permit'],model['set'],model['frequency']) for vals in family.values() for r in vals})
refs={r['id']:r['prompt'] for r in panel}
local=[]
cases=[('U03','four lights','five lights',(3,5)),('U03','red, yellow or green','red or blue',(2,4)),
       ('U03','lights','boxes',None),('U03','yellow or green','gray or grey',None),
       ('U03','any number of times','sometimes',None),('U03','A given color','A given shape',None),
       ('U03','a sequence','a collection',None),('U03','are there','none',None),
       ('U04','four keys','six keys',(6,3)),('U04','three keystrokes','two keystrokes',(4,2)),
       ('U04','every stroke','every screen',None),('U04','are legal','are forbidden',None),
       ('U04','sequence of three','selection of three',None),('U04','with four keys','with at most four keys',None),
       ('U04','Any key','Some key',None),('U04','any number of times','randomly',None)]
for idx,(name,old_,new,expect) in enumerate(cases):
 if old_ in refs[name]:local.append(dict(id=f'local-{idx}',prompt=refs[name].replace(old_,new),expected=list(expect) if expect else None))
for row in panel:
 row['expected']=[row['choices'],row['slots']] if row.get('policy')=='count' else None
checks=[*panel,*local,*[dict(id='boundary-'+str(j),prompt=r['prompt'],expected=None) for j,r in enumerate(guards)]]
all_sources=reviewed_rows(s)
for r in all_sources:
 checks.append(dict(id=r['label_id'],prompt=r['prompt'],expected=[r['annotation']['choices'],r['annotation']['slots']] if r['qualified'] else None))
for p in sorted((s.path/'count-scope-evidence/calibration').glob('*.json')):
 for r in json.loads(p.read_bytes()):checks.append(dict(id=r['label_id'],prompt=r['prompt'],expected=[r['annotation']['choices'],r['annotation']['slots']] if r['qualified'] else None))
observed=[]
for r in checks:
 result=read(model,r['prompt'])
 pred=[result[0].choices,result[0].slots] if result else None
 observed.append(dict(id=r['id'],prompt=r['prompt'],expected=r['expected'],got=pred))
bad=[r for r in observed if r['got'] and r['expected']!=r['got']]
_save(d/'sequence-model.json',model);_save(d/'sequence-qualification.json',dict(wrong=bad,observations=observed))
print('answers',[(r['id'],r['got']) for r in observed if r['got']],'wrong',len(bad),'checks',len(checks))
if '--admit' in sys.argv:
 assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
 assert not bad and all(next(r for r in observed if r['id']==n)['got'] for n in ('U03','U04'))
 assert sum(1 for r in observed if r['id'].startswith('local') and r['got'])>=4
 active=s.lookup_execution(CONTRACT);assert active.get('graph')==graph() and active.get('numeric_qualified')
 packed=zlib.compress(json.dumps(model,separators=(',',':'),sort_keys=True).encode(),9);p=[VERSION,b85encode(packed).decode()]
 previous=s.lookup_execution(key());assert not previous or previous['program']==p
 if not previous:s.admit(key(),p,dict(teacher_request_id=ids[0],native_checks=ids,proof="Qualified numeric, enumeration and all placed-constraint controls."))
 _save(d/'sequence-publication.json',dict(decision='verified' if previous else 'admitted',packed_bytes=len(packed),
      library_parent_table_bytes=(d.parents[4]/'scripts/data/count-transparent-noun-parents.zlib').stat().st_size,native_ids=ids))
