"""Package the signed intervention prompts, caching actual native calls only in personal evidence."""
from hashlib import sha256
from pathlib import Path
import json,re,sys
d=Path(__file__).resolve().parent;root=d.parents[4];sys.path.insert(0,str(root/'scripts'))
from moc_connected_teacher import teacher_configuration
from moc_admission import ram_admission_store
from moc_router_cycle import _save
store=ram_admission_store()
identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
dest=store.path/'count-scope-evidence/count-sequence-language.v1'/identity
shape={};req={}
for folder in ('frequency-receipts','sequence-operator-receipts'):
 for f in sorted((d/folder).glob('*.json')):
    row=json.loads(f.read_bytes());p=row['prompt'];field=next(iter(row['schema']['properties']))
    if field=='terms':continue
    words=[(group,pat) for group,pat in (
      ('frequency',r'Each label may occur ([a-z ]+)\.'),
      ('permit',r'Repetitions are (?:not )?([a-z]+)\.'),
      ('set',r'Each position is (\w+) to a label'),('background',r'^For an (\w+), write'),
      ('verb',r'^(\w+) a sequence of'),('event',r'([Rr]\w+) are (?:allowed|forbidden)\.'))]
    hits=[(g,m[1].lower()) for g,pat in words if (m:=re.search(pat,p))]
    if folder=='sequence-operator-receipts':hits=[h for h in hits if h[0]!='permit']
    else:hits=[h for h in hits if h[0]!='event']
    assert len(hits)==1,(hits,p)
    g,w=hits[0]
    if field=='count':
        n=list(map(int,re.findall(r'\b\d+\b',p)))
        if g=='set': s=n[0];c=len(re.search(r'The labels are (.+?)\.',p)[1].split(','))
        elif g=='event':c,s=n
        else:s,c=n
        truth=c**s
    elif field in ('ok','allowed'):truth='[A B]' in p
    elif field=='permitted':truth=True
    else:raise ValueError(field)
    data=[row[k] for k in ('instruction','prompt','schema')]
    digest=sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    req[digest]=data;_save(dest/(digest+'.json'),row)
    shape.setdefault(g,{}).setdefault(w,[]).append([digest,field,truth])
proof={g:{w:[tests] for w,tests in terms.items() if len(tests)=={'frequency':3,'permit':4,'set':2,'verb':2,'background':2,'event':4}[g]} for g,terms in shape.items()}
spec={'schema':'ANPM elementary sequence interventions v1','requests':req,'alternatives':proof}
(root/'scripts/data/count-sequence-semantics-v1.json').write_text(json.dumps(spec,separators=(',',':'),sort_keys=True)+'\n')
print('Portable native requests:',len(req), {g:len(x) for g,x in proof.items()})
