from pathlib import Path
from moc_purchase_selectors import acquire
from moc_admission import ram_admission_store
from moc_router_cycle import _save
out=acquire(ram_admission_store())
_save(Path(__file__).with_name('selector-evidence.json'),out)
print(len(out['selectors']),len(out['properties']))
