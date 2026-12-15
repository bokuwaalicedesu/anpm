import hashlib,json,os,sys
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]/'scripts'))
from moc_count_scope_teacher import job_item,VERSION
from moc_count_scope_recheck import recheck
from moc_admission import ram_admission_store
from moc_ram_guard import require_headroom
from moc_router_cycle import _save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=ram_admission_store();dest=here/'reviewed';dest.mkdir(exist_ok=True)
for file in sorted((here/'lessons').glob('*.json')):
    if file.stem not in ('H04','H11','H10'):continue
    if (dest/file.name).exists():continue
    require_headroom();event=json.loads(file.read_bytes());item=job_item(store,event['source'])
    result=recheck(store,item,event)
    if not result.get('recheck_calls'):continue
    _save(dest/file.name,result)
    _save(store.path/'count-scope-evidence'/VERSION/(hashlib.sha256(item['prompt'].encode()).hexdigest()+'-final.json'),result)
    print(file.stem,[(r['qualified'],r.get('source_recheck')) for r in result['examples']],flush=True)
