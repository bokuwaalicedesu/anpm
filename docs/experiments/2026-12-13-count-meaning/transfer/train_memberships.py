from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_code_domain import scope_memberships
from moc_router_cycle import _save
_save(Path(__file__).with_name("credential-membership.json"),scope_memberships(ram_admission_store()))
