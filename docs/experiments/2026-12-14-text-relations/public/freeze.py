"""Snapshot serving records and source revisions without modifying the running ANPM."""
from hashlib import sha256
import json,os,sys,shutil
from pathlib import Path
from moc_ram_guard import require_headroom
from moc_ram import RamAdmissions
from moc_router_cycle import status,FOLDER
from inkling import save_report
D=Path(__file__).resolve().parent
BASE=Path.home()/'.local/state/anpm/pathways'
cache=Path.home()/'.cache/anpm/study/2026-12-14-text-relations/public'
batch,phase=sys.argv[1:]
out=D/batch/f'checkpoint-{phase}.json'
target=cache/batch/phase
require_headroom()
def hashes(root,pattern):
    return {f.name:sha256(f.read_bytes()).hexdigest() for f in sorted(root.glob(pattern))}
if out.exists():
    assert hashes(target,'*.apm')==json.loads(out.read_bytes())['apm']
else:
    old=hashes(BASE,'*.apm')
    shutil.copytree(BASE,target)
    assert hashes(target,'*.apm')==old==hashes(BASE,'*.apm')
    store=RamAdmissions(target)
    memory=store.measure(scene_disk=True)
    assert not memory['checkpoint_errors']
    worker=status(target)
    code=hashes(Path('scripts'),'*.py')
    save_report(out,dict(snapshot=str(target),apm=old,code=code,memory=memory,
                         worker={k:v for k,v in worker.items() if k!='last_cycle'}))
print(target)
