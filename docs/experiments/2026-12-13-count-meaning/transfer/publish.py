"""Run the production predicate learner, with the frozen research mutations as release gates."""
import json
from hashlib import sha256
from pathlib import Path
from moc_admission import ram_admission_store
from moc_connected_teacher import teacher_configuration
from moc_count_guard_language import acquire
from moc_count_scope_teacher import reviewed_rows
from moc_count_predicate_store import update
from moc_router_cycle import _save

folder=Path(__file__).resolve().parent
profile=ram_admission_store()
state=profile.path/'count-scope-evidence'
identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
hints=acquire(state/'guard-language-v3'/identity)
controls=json.loads((folder/'release-controls.json').read_bytes())+json.loads((folder.parent/'verification/constraints/veto.json').read_bytes())
# Only counterexamples are carried between generations, never new authorizing evidence.
checks=[dict(label_id=row['id'],prompt=row['prompt'],qualified=False,annotation={}) for row in controls if not row['qualified']]
dst=state/'calibration'/(sha256(json.dumps(checks,sort_keys=True).encode()).hexdigest()+'.json')
_save(dst,checks)
calibration=[r for f in sorted((state/'calibration').glob('*.json')) for r in json.loads(f.read_bytes())]
report=update(profile,reviewed_rows(profile),hints,calibration)
_save(folder/'promotion.json',report)
print({k:v if k!='qualification' else {i:(len(j) if isinstance(j,list) else j) for i,j in v.items()} for k,v in report.items()})
