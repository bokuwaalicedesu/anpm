import json,sys,zlib,os,hashlib
from functools import partial
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_tiles import Assertions,from_sources,VERSION,template
from moc_count_scope_teacher import reviewed_rows
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_repeated_choices import CONTRACT,graph
from moc_context_links import contract_id
from base64 import b85encode
s=ram_admission_store();rows=reviewed_rows(s)
for p in sorted((s.path/'count-scope-evidence/meaning-examples').rglob('*rows*.json')):
    items=json.loads(p.read_bytes())
    if isinstance(items,list):rows.extend([r for r in items if 'annotation' in r])
groups=[json.loads(f.read_bytes()) for f in sorted(d.glob('[0-9].json'))]
model=from_sources(rows,groups);read=Assertions(model)
report={}
def check(group,pr,c=None,n=None):
    r=read.read(pr);pred=(r[0].choices,r[0].slots) if r else None
    report.setdefault(group,[]).append(dict(text=pr,expected=(c,n) if c else None,got=pred,correct=(c,n)==pred if c else pred is None))
for r in rows:
    a=r["annotation"]
    check('teacher evidence' if r['qualified'] else 'teacher negatives',r["prompt"],a["choices"] if r["qualified"] else None,a["slots"])
for f in (s.path/'count-scope-evidence/calibration').glob('*.json'):
    for r in json.loads(f.read_bytes()):
        if not r["qualified"]:check('boundary',r['prompt'])
# New texts require a subject and values from distinct evidence and a new
# numeric setting. These crossed examples intentionally test grammar coverage.
for family,c,n,names in ((0,4,2,('passcode','position','digit')),(1,7,4,('code','slot','symbol')),
                         (2,6,3,('output','position','option'))):
    layout,assign,supply,req=(next((g[k]["source"] for g in groups[family:]+groups[:family] if k in g),None) for k in ('layout','assignment','supply','request'))
    q=" ".join((assign,layout,supply,req))
    import re
    for tag,value in (("output",names[0]),("position",names[1]),("option",names[2])):
        q=re.sub(r'\b'+tag+r'(s?)\b',lambda m:value+m[1],q,flags=re.I)
    q=q.replace(' 3 ',' '+str(n)+' ').replace(' 5 ',' '+str(c)+' ')
    check('constructed new bindings',q,c,n)
    check('extra modifier',q+" Use each value at most once.")
    check('questioned premise',q.replace('.', '?',1))
    check('target mutation',q.replace('exactly one','at most one'))
    check('negated',q.replace('freely reusable','never reusable'))
    check('different amount',q.replace('exactly one','exactly two'))
    check('different entity',q.replace('freely reusable','a fixed value'))
from collections import Counter
for group,rs in report.items():print(group,Counter(r['correct'] for r in rs),flush=True)
_save(d/'qualification.json',dict(measurements=report,heads=model['head'],tile_count=len(model['claims'])))
if '--admit' in sys.argv:
    assert os.environ.get("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
    assert (s.lookup_execution(CONTRACT) or {}).get('graph')==graph()
    if any(any(not r['correct'] for r in vals) for group,vals in report.items() if group not in ('teacher evidence','constructed new bindings')):raise ValueError('Incorrect acceptance')
    if sum(x['correct'] for x in report['constructed new bindings'])<2:raise ValueError('No demonstrable binding coverage')
    blob=zlib.compress(json.dumps(model,sort_keys=True,separators=(',',':')).encode(),9)
    content=hashlib.sha256(blob).hexdigest()
    from moc_count_tiles import persist
    print('published',persist(s,model,dict(teacher_request_id=content,proof='Paired role/numeric transfer and boundary rejections.',tile_count=len(model['claims']))))
