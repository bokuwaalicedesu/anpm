"""Acquire and persist teacher-authored, source-independent clauses."""
import os,sys,json
from pathlib import Path
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_tiles import VERSION,STYLES,acquire
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
from moc_admission import ram_admission_store
from moc_connected_teacher import teacher_configuration
from hashlib import sha256
store=ram_admission_store()
identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
base=store.path/'count-scope-evidence'/VERSION/identity
assert os.environ.get("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
for value in sys.argv[1:]:
    i=int(value);target=base/str(i)/'learned.json'
    if target.exists():continue
    require_headroom();x=acquire(target.parent,STYLES[i]);_save(target,x);_save(d/(str(i)+'.json'),x)
    print(i,[(k,v['source']) for k,v in x.items()],flush=True)
