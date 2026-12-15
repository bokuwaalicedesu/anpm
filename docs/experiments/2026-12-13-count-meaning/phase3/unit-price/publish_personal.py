"""Replay an authentic foreground source through the configured ordinary teaching entry point."""
import json,sys,os,shutil
from pathlib import Path
from hashlib import sha256
from time import perf_counter
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_router_text import teach
from moc_router_cycle import _save
from moc_admission import ram_admission_store
from moc_receipt_equation import contract
from moc_ram_guard import require_headroom
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
base=json.loads((d.parent/'113-120/batch/row-117.json').read_bytes())
item=dict(base['review']);store=ram_admission_store();item['store']=str(store.path)
assert not store.lookup_execution(contract(item['prompt']))
truth=json.loads((d/'foreground-qualification.json').read_bytes());assert len(truth)==12 and all(r['correct'] for r in truth)
# Restore only the actual native receipt files verified in isolation. The
# working store always builds its own program through the normal worker.
src=d/'targeted-store/receipt-equation-evidence';dest=store.path/'receipt-equation-evidence'
for f in sorted(src.rglob('*.json')):
    to=dest/f.relative_to(src)
    if to.exists():assert to.read_bytes()==f.read_bytes()
    else:to.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,to)
probes=item['probes'];calls=[]
def nominate(question,labels):
    saved=next((p for p in probes if p['question_sha256']==sha256(question.encode()).hexdigest() and sorted(p['choices'])==sorted(labels)),None)
    if saved is None:
        from moc_router_cycle import _native
        raw=_native(question,labels);picked=(raw.get('teacher_answer') or raw.get('answer')).strip();_save(d/'publication-vote.json',raw)
        if picked not in labels:raise ValueError("Missing publication vote")
        calls.append(raw['id']);return picked
    calls.append(saved['request_id']);return saved['label']
start=perf_counter();out=teach(item,nominate);out['elapsed_ms']=(perf_counter()-start)*1000
out['source']=item['teacher_id'];out['nominations']=calls
_save(d/'personal-publication.json',out);print(out,flush=True)
assert out['decision']=='admitted'
