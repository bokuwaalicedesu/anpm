from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_modal_words import acquire
from moc_router_cycle import _save
state=ram_admission_store();data=acquire(state);_save(Path(__file__).resolve().parent/'typed-modals.json',data)
