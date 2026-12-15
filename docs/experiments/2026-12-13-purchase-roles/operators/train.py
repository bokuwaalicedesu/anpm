import os
from pathlib import Path
from moc_admission import ram_admission_store
from moc_purchase_operator_lessons import acquire
from moc_router_cycle import _save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
rows=acquire(ram_admission_store());_save(Path(__file__).with_name('qualified.json'),rows)
print([(r['role'],r['text']) for r in rows],flush=True)
