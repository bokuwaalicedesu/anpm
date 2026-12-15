from pathlib import Path
import json
from moc_admission import ram_admission_store
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_constructors import VERSION,mathematical_types
from moc_router_cycle import _save
s=ram_admission_store();r=mathematical_types(s);d=s.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration())/'formal-types'
_save(Path(__file__).resolve().parent/'formal-types.json',json.loads((d/'verified.json').read_bytes()))
print(list(r),flush=True)
