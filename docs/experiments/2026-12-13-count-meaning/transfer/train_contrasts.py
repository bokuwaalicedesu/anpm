from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_predicate_contrast import acquire
from moc_router_cycle import _save
rows=acquire(ram_admission_store());_save(Path(__file__).resolve().parent/'typed-contrasts.json',rows)
print(len(rows),flush=True)
