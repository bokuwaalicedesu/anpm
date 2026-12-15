"""Run isolated checks only for independently witnessed disputed events."""
import os
from pathlib import Path
from moc_admission import ram_admission_store
from moc_context_links import contract_id
from moc_router_cycle import _save
from moc_role_projection import reader_key,readers
from moc_role_isolation import examine
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
D=Path(__file__).resolve().parent
S=Path.home()/".cache/anpm/study/2026-12-14-text-relations/coach"
store=ram_admission_store(S)
for i,m in readers(store):
    if "parent" in m: continue
    record=store.lookup_id(contract_id(reader_key(i)))["provenance"]
    folder=S/record["source_path"]
    proof,restore=examine(folder,m)
    _save(D/("probe"+str(i)+".json"),dict(proof=proof,restored=restore))
    print(m['topic'],restore,flush=True)
