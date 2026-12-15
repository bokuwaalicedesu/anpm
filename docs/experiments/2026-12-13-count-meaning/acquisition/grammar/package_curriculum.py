"""Preserve a small portable *test* curriculum. No teacher predictions are bundled."""
from pathlib import Path
import json,hashlib,re,sys
d=Path(__file__).resolve().parent;root=d.parents[4];sys.path.insert(0,str(root/'scripts'))
from moc_count_meaning import stem
from moc_connected_teacher import teacher_configuration
from moc_admission import ram_admission_store
from moc_router_cycle import _save
identity=hashlib.sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
profile=ram_admission_store()
registry=profile.path/'count-scope-evidence/count-finite-language.v1'/identity
requests={};checks={};all_calls={}
def packet(path):
    rr=json.loads(path.read_bytes());dataset=[rr[k] for k in ('instruction','prompt','schema')]
    key=hashlib.sha256(json.dumps(dataset,separators=(',',':'),sort_keys=True).encode()).hexdigest()
    requests[key]=dataset
    _save(registry/(key+'.json'),rr)
    return key,rr
for f in sorted((d/'operator-challenges').glob('cause-*-0.json')):
 pair=[packet(f),packet(f.with_name(f.name.replace('-0.json','-1.json')))]
 trial={}
 for j,(key,r) in enumerate(pair):
    tasks=json.loads(r['prompt']);ordinals={};bad=None
    for field,s in tasks.items():
        m=re.search(r'(?:beads|voices) (\w+) a different',s);term=m[1]
        if term=='preserves':bad=field
        ordinals[stem(term)]=field
    assert bad
    for w,label in ordinals.items():
        if label!=bad:trial.setdefault(w,[]).extend([[key,bad,False],[key,label,True]])
 checks.setdefault('produced',{}).update({w:[c] for w,c in trial.items() if len(c)==4})
for f in sorted((d/'relation-checks').glob('table-*.json')):
 w=f.stem.split('-',1)[1];key,_=packet(f);proof=[[key,name,v] for name,v in zip(('b1','b2','b3','b4'),(True,False,False,True))]
 kw,_=packet(f.with_name('world-'+w+'.json'));options=[[*proof,[kw,'count',2]]]
 if (p:=f.with_name('proper-grade-'+w+'.json')).exists():
    mk,_=packet(p);options.append([*proof,*[[mk,name,v] for name,v in zip(('v1','v2','v3','v4'),(False,True,True,False))]])
 checks.setdefault('effect',{})[stem(w)]=options
for f in sorted((d/'finite-operator-receipts').glob('permit-*-0.json')):
 w=f.stem[7:-2];read,_=packet(f);reverse,_=packet(f.with_name(f.name.replace('-0.json','-1.json')))
 checks.setdefault('permit',{})[stem(w)]=[[[read,'reply','YES'],[reverse,'reply','NO']]]
proof={}
for f in sorted((d/'event-receipts').glob('counts-*.json')):
 _,w,q,mode=f.stem.split('-');key,_=packet(f);n=int(q)
 proof.setdefault(stem(w),[]).append([key,'count',n**2 if mode=='allowed' else n*(n-1)])
checks['repeat']={w:[v] for w,v in proof.items() if len(v)==4}
schema={'schema':'ANPM elementary relation interventions v1','requests':requests,'alternatives':checks}
(root/'scripts/data/count-finite-semantics-v1.json').write_text(json.dumps(schema,ensure_ascii=False,separators=(',',':'),sort_keys=True)+'\n')
print(len(requests),'requests; cache at',registry)
