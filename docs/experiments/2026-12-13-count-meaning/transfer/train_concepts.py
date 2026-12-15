from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_scope_teacher import reviewed_rows
from moc_count_concepts import acquire
from moc_router_cycle import _save
s=ram_admission_store();r=acquire(s,reviewed_rows(s));_save(Path(__file__).resolve().parent/'typed-operators.json',r);print({k:len(v) for k,v in r.items()})
