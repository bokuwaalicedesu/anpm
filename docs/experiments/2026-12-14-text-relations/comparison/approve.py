"""Apply tighter comparison constraints, using only already-collected teacher receipts."""

from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
import sys, os, shutil, socket
from moc_admission import ram_admission_store
from moc_context_links import contract_id
from moc_role_projection import reader_key, graph_key, infer, readers
from moc_router_cycle import _save, _read
from moc_router_text import teach

assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(
    os.getppid()
) and socket.if_nameindex() == [(1, "lo")]
stage = sys.argv[1]
D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
base = Path.home() / ".local/state/anpm/pathways"
assert stage in ("nomination", "promotion")
reference = C / "comparison"
worker = _read(D / "worker.json")["feedback"]
assert worker["decision"] == "admitted"
src_record = ram_admission_store(reference).lookup_id(worker["contract_id"])
src = Path(src_record["provenance"]["source_path"])
old = _read(reference / src / "qualification.json")["data"]
hashes = {
    p.name: sha256(p.read_bytes()).hexdigest()
    for p in Path("scripts").glob("moc_role_*.py")
    if p.name != "moc_role_graph_view.py"
}
dst = base if stage == "promotion" else shutil.copytree(base, C / "comparison-checked")
if stage == "promotion":
    fitted = _read(D / "nomination.json")
    assert hashes == fitted["hashes"]
store = ram_admission_store(dst)
slot = len(list(readers(store)))
assert slot == 9
shutil.copytree(
    reference / src,
    dst / src,
    ignore=shutil.ignore_patterns("qualification.json", "*.lock"),
)
with patch(
    "moc_connected_teacher._complete",
    side_effect=AssertionError("No new teacher calls"),
):
    outcome = teach(
        dict(worker, store=str(dst)), lambda *args: worker["probes"][0]["label"]
    )
print(outcome)
assert outcome["decision"] == "admitted"
data = _read(dst / src / "qualification.json")["data"]
assert data["table"] == old["table"] and infer(worker["prompt"], store)
assert all(data[k].items() <= old[k].items() for k in ("q", "e"))
assert all(h in old["transform"] for h in data["transform"])
keys = (contract_id(reader_key(slot)), contract_id(graph_key(data["table"])))
receipt = dict(
    code=outcome,
    result=data,
    hashes=hashes,
    record={k: contract_id(store.lookup_id(k)) for k in keys},
)
if stage == "promotion":
    assert receipt == fitted
_save(D / (stage + ".json"), receipt)
