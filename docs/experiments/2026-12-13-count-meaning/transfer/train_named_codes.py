from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_code_domain import additional_types
from moc_router_cycle import _save
_save(Path(__file__).with_name("named-codes.json"),additional_types(ram_admission_store()))
