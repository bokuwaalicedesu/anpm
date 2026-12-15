from pathlib import Path
from hashlib import sha256
import json
from moc_admission import ram_admission_store
from moc_count_scope_teacher import reviewed_rows
from moc_count_result_types import acquire,propose
from moc_router_cycle import _save
D=Path(__file__).resolve().parent
s=ram_admission_store()
j={sha256(x['prompt'].encode()).hexdigest() for x in json.loads((D.parent/'evaluation/panel.json').read_bytes())['rows'] if x['id'][0] in 'JV'}
rows=[r for r in reviewed_rows(s) if r.get('source_group') not in j]
print('candidates', [k for k,_ in propose(rows)],flush=True)
out=acquire(s,rows);_save(D/'result-heads.json',out)
