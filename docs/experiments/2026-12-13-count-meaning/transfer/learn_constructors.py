from pathlib import Path
import json
from moc_admission import ram_admission_store
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_constructors import VERSION,acquire
from moc_router_cycle import _save
state=ram_admission_store();types=acquire(state)
d=state.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration())
_save(Path(__file__).resolve().parent/'constructor-proof.json',json.loads((d/'verified.json').read_bytes()))
print(list(types),flush=True)
