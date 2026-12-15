"""Observed purchase misses. Each learner starts independently from the active G5 store."""
import os, json, shutil
from pathlib import Path
from hashlib import sha256
from time import perf_counter
os.environ['ANPM_ROUTER_TEACHING']='off'
os.environ['ANPM_SLEEP_GENERATIONS']='off'
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_router_cycle import _save
from moc_receipt_role_teacher import qualify,applicable
from moc_purchase_roles import _latest,lookup

D = Path(__file__).resolve().parent
CACHE = Path.home()/'.cache/anpm/study/2026-12-14-purchase-transfer/final-coaching'
BASE = Path.home()/'.local/state/anpm/pathways'
PRE=json.loads((D.parent/'recovery/automatic.json').read_bytes())
G5 = PRE['hash']

def identity(store):
    i,payload=_latest(store)
    return (i,sha256(payload.encode()).hexdigest())

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def item(first):
    n = first['native']
    assert n and n['answer'] and n['id']
    return dict(prompt=first['prompt'],teacher_id=n['id'],teacher_answer=n['answer'],teacher_finish=n['finish_reason'])

def main():
    assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
    require_headroom()
    baseline=Path(PRE['candidate'])
    CACHE.mkdir(exist_ok=True,parents=True)
    assert baseline.is_dir()
    assert identity(RamAdmissions(baseline))==(5,G5)
    inputs=json.loads((D/'inputs.json').read_bytes())
    for name,q in inputs.items():
        src=D/name;src.mkdir(exist_ok=True)
        shadow=CACHE/name
        if (src/'summary.json').is_file():continue
        if not shadow.exists():shutil.copytree(baseline,shadow)
        store=RamAdmissions(shadow)
        assert identity(store)==(5,G5) and lookup(store,q) is None
        first=src/'foreground.json'
        if not first.exists():
            require_headroom()
            run=ask_moc(q,save=False,general_max_tokens=2600,admissions_path=shadow)
            _save(first,{k:run.get(k) for k in ('id','prompt','native','route','route_kind','answer','request_us','prompt_rows','decode_rows')})
        x=item(json.loads(first.read_bytes()))
        eligible=bool(applicable(x))
        before=perf_counter()
        result=qualify(x,store,'basic_economics')
        elapsed=perf_counter()-before
        changed={}
        for folder in ('purchase-role-evidence','purchase-role-evidence-v1'):
            for p in (shadow/folder).rglob('*.json'):
                rel=p.relative_to(shadow)
                if (baseline/rel).is_file() and digest(baseline/rel)==digest(p):continue
                dest=src/'delta'/rel
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(p,dest)
                changed[str(rel)]=digest(dest)
        summary=dict(id=name,source_id=sha256(q.encode()).hexdigest(),eligible=eligible,
                     wall_s=elapsed,qualification=result,packed=identity(store),
                     foreground=digest(first),changed=changed,shadow=str(shadow))
        _save(src/'summary.json',summary)
        print(name,'eligible',eligible,result,summary['packed'],elapsed,flush=True)

if __name__=='__main__':
    if os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid()):
        main()
    else:
        import sys
        from moc_training_supervisor import supervise
        raise SystemExit(supervise([sys.executable,__file__],D/'teaching-ram.json'))

