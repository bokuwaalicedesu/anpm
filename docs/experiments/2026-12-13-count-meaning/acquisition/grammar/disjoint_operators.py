import hashlib,json,sys,os
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_assertion_operators import acquire
from moc_count_scope_teacher import reviewed_rows
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_connected_teacher import teacher_configuration
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
s=ram_admission_store(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after');h=hashlib.sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
out=acquire(d/'operator-receipts'/h,reviewed_rows(s))
_save(d/'operators-disjoint.json',out)
print({k:sorted(v) for k,v in out.items()})
