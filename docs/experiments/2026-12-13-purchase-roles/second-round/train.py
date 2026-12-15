"""Use four already scored inputs as ordinary teacher fallback observations."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import json,os,shutil
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_ram_guard import require_headroom
from moc_receipt_role_teacher import observation,nominated,ground,repair_item_ownership,check_relationships,finalize,teacher_folder,foreground_agrees
from moc_router_cycle import _save
d=Path(__file__).resolve().parent; store=ram_admission_store()
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
os.environ['ANPM_ROUTER_TEACHING']='off'

def one(src):
    code,q=src['id'],src['prompt']; sig=sha256(q.encode()).hexdigest()
    case=d/'work'/code;case.mkdir(parents=True,exist_ok=True)
    fg=case/'foreground.json'
    if not fg.exists():
        require_headroom();out=ask_moc(q,save=False,general_max_tokens=2600)
        _save(fg,{k:out.get(k) for k in ('id','prompt','native','route','route_kind','answer','prompt_rows','decode_rows','latency_ms')})
    read=json.loads(fg.read_bytes());native=read['native']
    if not native or native['finish_reason']!='eos':
        record=dict(id=code,status='withheld',reason='No complete ordinary teacher answer',route=read['route']);_save(case/'decision.json',record);return record
    try:
        if not nominated(case,q):raise ValueError('No confirmed single-item request')
        obs=repair_item_ownership(case,observation(case,q));g=ground(obs)
        if not foreground_agrees(read['answer'],g['cents']):raise ValueError('The foreground price conflicted with the source verifier.')
        checks=check_relationships(g,case);r=finalize(obs,checks,store);r['foreground_teacher_id']=native['id']
        out=dict(status='qualified',source_id=sig,id=code,cents=r['cents'],checks=len(r['checks']),foreground_teacher_id=native['id'])
        _save(case/'qualified.json',r)
    except (ValueError,KeyError,RuntimeError) as e:out=dict(status='withheld',id=code,reason=str(e),source_id=sig,foreground_teacher_id=native['id'])
    _save(case/'decision.json',out);personal=teacher_folder(store)/sig;shutil.copytree(case,personal,dirs_exist_ok=True)
    print(out,flush=True);return out
if __name__=='__main__':
 prompts=json.loads((d/'observed.json').read_bytes())
 with ThreadPoolExecutor(max_workers=2) as pool:rows=list(pool.map(one,prompts))
 _save(d/'acquisition.json',rows)
