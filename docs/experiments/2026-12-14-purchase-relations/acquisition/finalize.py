"""Verify repeatable acquisition from native receipts only. Never publishes a serving candidate."""
from contextlib import ExitStack
from hashlib import sha256
import json, os, shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_receipt_role_teacher import nominated,observation,ground,repair_item_ownership,check_relationships,finalize,foreground_agrees
from moc_router_cycle import _save

D=Path(__file__).resolve().parent
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=ram_admission_store()
ledger={};rows=[];decisions=[]
with TemporaryDirectory() as tmp,ExitStack() as disabled:
    for method in ('moc_count_guard_language.request_teacher','moc_receipt_observations.request_teacher','moc_connected_teacher.request_teacher'):
        disabled.enter_context(patch(method,side_effect=AssertionError('Extra call on offline replay.')))
    for src in sorted((D/'work').iterdir()):
        out=Path(tmp)/src.name;out.mkdir()
        for file in src.glob('*.json'):
            obj=json.loads(file.read_bytes())
            native=obj.get('native') if isinstance(obj,dict) else None
            if not isinstance(native,dict) or 'id' not in native:continue
            shutil.copy2(file,out/file.name)
            usage=native.get('usage') or {}
            ledger.setdefault(native['id'],dict(id=native['id'],case=src.name,task=file.stem,file=str(file.relative_to(D)),
                inputs=usage.get('input',native.get('prompt_rows')),outputs=usage.get('output',native.get('decode_rows')),
                finish=native.get('finish_reason'),ms=native.get('elapsed_ms') or native.get('wall_ms')))
        fg=json.loads((out/'foreground.json').read_bytes())['native']
        q=json.loads((src/'foreground.json').read_bytes())['prompt']
        assert nominated(out,q)
        obs=repair_item_ownership(out,observation(out,q)); proposal=ground(obs)
        assert foreground_agrees(fg['answer'],proposal['cents'])
        checks=check_relationships(proposal,out);fresh=finalize(obs,checks,store)
        fresh['foreground_teacher_id']=fg['id']
        saved=json.loads((src/'qualified.json').read_bytes())
        assert fresh==saved,(src.name,'candidate differs')
        rows.append(saved)
        first=json.loads((src/'initial-decision.json').read_bytes())
        decisions.append(dict(id=src.name,first=first['status'],reason=first.get('reason'),now='qualified',
            price_cents=fresh['cents'],checks=len(checks),
            source_id=fresh['source_id'],port_spans=fresh['ports'],referents=fresh.get('referents',[])))
assert len(rows)==8 and all(v.get('qualified') for v in rows)
_save(D/'qualified.json',rows)
_save(D/'replayed.json',dict(sha256=sha256((D/'qualified.json').read_bytes()).hexdigest(),sources=decisions,
    teacher_calls_on_rebuild=0,serving_records_added=0))
counts=dict(calls=len(ledger),input_positions=sum(x['inputs'] for x in ledger.values()),output_positions=sum(x['outputs'] for x in ledger.values()),
            summed_call_ms=sum(x.get('ms') or 0 for x in ledger.values()),incomplete=sum(x.get('finish')!='eos' for x in ledger.values()))
_save(D/'native-costs.json',dict(counts=counts,requests=list(ledger.values())))
print(len(rows),counts,flush=True)
