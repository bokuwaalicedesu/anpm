from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_code_domain import acquire
from moc_router_cycle import _save
out=acquire(ram_admission_store())
_save(Path(__file__).with_name("code-types.json"),out)
