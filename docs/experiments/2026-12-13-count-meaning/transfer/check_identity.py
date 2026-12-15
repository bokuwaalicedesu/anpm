from pathlib import Path
from moc_count_slot_interventions import confirm_identity
from moc_admission import ram_admission_store
from moc_count_scope_teacher import reviewed_rows
from moc_router_cycle import _save
from hashlib import sha256
import json
d=Path(__file__).resolve().parent;s=ram_admission_store();j={sha256(r['prompt'].encode()).hexdigest() for r in json.loads((d.parent/'evaluation/panel.json').read_bytes())['rows'] if r['id'][0] in 'JV'}
_save(d/'identity.json',confirm_identity(s,[r for r in reviewed_rows(s) if r.get('source_group') not in j]))
