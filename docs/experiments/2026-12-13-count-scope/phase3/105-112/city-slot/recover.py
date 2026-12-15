"""Wake the default re-review cycle. Reuse the native source answer saved by the Phase 3 runner."""
from pathlib import Path
import hashlib,json,os,sys,time
H=Path(__file__).resolve().parent;ROOT=H.parents[5]
sys.path.insert(0,str(ROOT/'scripts'))
from moc_ram_guard import require_headroom
from moc_admission import ram_admission_store
from inkling import save_report
import moc_router_cycle as cycle
from moc_missing_slot import revisit
from moc_training_supervisor import supervise
if os.getenv('ANPM_RAM_SUPERVISOR_PID')!=str(os.getppid()):
    raise SystemExit(supervise([sys.executable,__file__],report=H/'ram.json'))
store=ram_admission_store()
item=json.loads((H.parent/'batch/row-105.json').read_bytes())['review']
event=cycle.MISSING_SLOT_REVIEW+'/'+item['id']
key=hashlib.sha256(('request\0'+event).encode()).hexdigest()
journal=Path(store.path)/cycle.FOLDER
cycle.resume(store)
file=journal/'done'/(key+'.json')
while not file.exists():
    require_headroom();time.sleep(.7)
row=json.loads(file.read_bytes())
save_report(H/'review.json',row)
print(row.get('decision'),row.get('reason'),row.get('teaching_issue'),row.get('slot_construction'),flush=True)
