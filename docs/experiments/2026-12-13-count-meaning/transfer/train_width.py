from pathlib import Path
from moc_count_typed_width import acquire
from moc_admission import ram_admission_store
from moc_router_cycle import _save
r=acquire(ram_admission_store());_save(Path(__file__).resolve().parent/'typed-width.json',r)
