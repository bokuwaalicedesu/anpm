"""Verify the previous ordinal and every new source against the original training split."""
import hashlib,itertools,json,os,runpy
from pathlib import Path
from moc_connected_teacher import teacher_configuration
from moc_ram_guard import require_headroom
from moc_router_cycle import status
from inkling import save_report
D=Path(__file__).resolve().parent
DATA=Path.home()/".local/share/anpm/corpora/phase3-v1/prepared"
BASE=Path.home()/".local/state/anpm/pathways"
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):
    return json.loads(path.read_bytes())
stream=runpy.run_path('scripts/export-phase3-batch.py')['read_stimuli'](DATA)
sources=list(itertools.islice(stream,193))
prev=D.parent/'161-169'
old=read(prev/'batch/results.json')
assert read(prev/'training.json')['examples']==sources[160:169]
assert all(r['source_id']==s['id'] for r,s in zip(old['rows'],sources[160:169]))
assert old['rows'][-1]['ordinal']==169 and teacher_configuration()==old['manifest']['teacher']
assert len(sources)==len(set(r['id'] for r in sources))==193
skip,=read(D.parent/'withheld.json')
assert skip['id']==sources[136]['id'] and skip['ordinal']==137
groups={}
flat=[]
for f in sorted(D.glob("*/training.json")):
    data=read(f);start=data['offset'];rows=data['examples']
    assert rows==sources[start:start+len(rows)] and data['split']=="train"
    panel=[dict(ordinal=i,prompt=r['prompt']) for i,r in enumerate(rows,start+1)]
    dest=f.parent/'repeat.json'
    if dest.exists():assert read(dest)==panel
    else:save_report(dest,panel)
    groups[f.parent.name]=dict(records=len(rows),source_sha256=digest(f),repeat_sha256=digest(dest))
    flat.extend(r['ordinal'] for r in panel)
assert flat==[i for i in range(170,194)]
state=status(BASE)
preflight=dict(start=170,through=193,eligible=len(flat),withheld=[],groups=groups,
               corpus_manifest_sha256=digest(DATA/'manifest.json'),
               teacher=teacher_configuration(),store=str(BASE),
               initial_worker={k:v for k,v in state.items() if k!="last_cycle"},
               available_ram=require_headroom(),
               previous_receipt_sha256=digest(prev/'batch/results.json'))
if not (D/'preflight.json').exists():save_report(D/'preflight.json',preflight)
print('Validated',len(flat),'distinct training inputs and previous nine. New teacher calls: 0.')
