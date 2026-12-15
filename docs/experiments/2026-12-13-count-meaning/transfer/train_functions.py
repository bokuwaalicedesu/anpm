from pathlib import Path
from hashlib import sha256
import json
from moc_count_scope_teacher import reviewed_rows
from moc_admission import ram_admission_store
from moc_count_slot_interventions import acquire
from moc_router_cycle import _save
p=Path(__file__).resolve().parent
store=ram_admission_store()
seen={sha256(r['prompt'].encode()).hexdigest() for r in json.loads((p.parent/'evaluation/panel.json').read_bytes())['rows'] if r['id'][0] in 'JV'}
r=acquire(store,[r for r in reviewed_rows(store) if r.get('source_group') not in seen]);_save(p/'functional-terms.json',dict(terms=r[0],actions=r[1]))
