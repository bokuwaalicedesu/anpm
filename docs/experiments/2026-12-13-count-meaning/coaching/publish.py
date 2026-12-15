"""Publish the now-observed source lessons with the enriched controls, including V04."""
import json,os,sys,hashlib
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_count_scope_teacher import reviewed_rows,_receipt_role_records,dependency_words
from moc_count_scope import publish,_latest,record_authority
from moc_count_guard_language import acquire
from moc_connected_teacher import teacher_configuration
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
assert all((d/f'{g}{i:02}.json').is_file() for g in ('J','V') for i in range(1,13))
store=ram_admission_store(); require_headroom()
rows=reviewed_rows(store);tests=json.loads((d.parent/'evaluation/panel.json').read_bytes())['rows']
veto=next(r['prompt'] for r in tests if r['id']=='V04');assert not any(r['qualified'] for r in rows if r['prompt']==veto)
cal=[]
for f in sorted((store.path/'count-scope-evidence/calibration').glob('*.json')):cal+=json.loads(f.read_bytes())
checks=json.loads((d.parent/'verification/constraints/veto.json').read_bytes())
cal.extend(dict(label_id=f'whole-{i}',prompt=r['prompt'],qualified=False,annotation={}) for i,r in enumerate(checks))
identity=hashlib.sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
hints=acquire(store.path/'count-scope-evidence/guard-language-v3'/identity)
g=_latest(store)[0];r=publish(store,rows,validation=cal,hints=hints,role_records=_receipt_role_records(store),cardinals=dependency_words(store))
if r['decision'] in ('admitted','verified'):record_authority(store,dict(teacher_request_id='count-scope-evidence',proof='Full source, scope integrity, old and prospective controls.'))
_save(d/'publication.json',dict(previous_generation=g,records=len(rows),control_rows=len(cal),release=r,
    qualified_source_ids=[c['id'] for c in tests if c['id'].startswith(('J','V')) and any(v['prompt']==c['prompt'] and v['qualified'] for v in rows)]))
print(g,r['decision'],r.get('generation'),r.get('wrong'),r.get('reason'),flush=True)
