from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_modal_recheck import acquire
from moc_router_cycle import _save
r=acquire(ram_admission_store());_save(Path(__file__).resolve().parent/'verified-modality.json',r)
