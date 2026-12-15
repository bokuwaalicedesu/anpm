"""Rebuild the signed clarification with only the price graph and its native evidence."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,os,shutil
from moc_admission import ram_admission_store
from moc_ram import RamAdmissions
from moc_client import native_control
from moc_connected_teacher import teacher_configuration
from moc_receipt_role_teacher import executable_target,teacher_folder,qualify
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
d=Path(__file__).resolve().parent
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
home=ram_admission_store()
src=next((d/'work').glob('*/referent-review.json')).parent
obs=json.loads((src/'observations.json').read_bytes())
fg=src/'ordinary-control.json'
if not fg.exists():
    require_headroom();n=native_control(obs['prompt'],None,general_text=True,max_tokens=2400)
    _save(fg,{'native':n})
n=json.loads(fg.read_bytes())['native']
assert n.get('finish_reason')=='eos'
item=dict(prompt=obs['prompt'],teacher_finish='eos',teacher_answer=n['answer'],teacher_id=n['id'])
with TemporaryDirectory() as t, ExitStack() as guards:
    store=RamAdmissions(Path(t));key,_=executable_target(home);backup=home.lookup(key)
    store.admit(key,backup['program'],backup['provenance'])
    shutil.copytree(src,teacher_folder(store)/obs['source_id'])
    before=len(store.records(include_evidence=False))
    for name in ('moc_count_guard_language.request_teacher','moc_receipt_observations.request_teacher','moc_connected_teacher.request_teacher'):
        guards.enter_context(patch(name,side_effect=AssertionError('Disconnected teacher was called.')))
    r=qualify(item,store,'basic_economics')
    after=len(store.records(include_evidence=False))
    assert r and r['decision']=='admitted' and after==before+2
    print(r['decision'],before,after,flush=True)
    _save(d/'cold-clarification.json',dict(original_foreground_teacher=n['id'],answer=n['answer'],initial_records=before,
        final_records=after,teacher_calls_during_rebuild=0,result=r))
