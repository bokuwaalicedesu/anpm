"""Re-qualify in input order. Block model calls and compare every compiled record to the nomination."""

from hashlib import sha256
import os, shutil, socket, sys
from pathlib import Path
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_context_links import contract_id
from moc_router_cycle import _save, _read
from moc_router_text import teach
from moc_role_projection import infer, VERSION, readers, reader_key, graph_key
import moc_role_projection
assert Path(moc_role_projection.__file__).resolve()==Path("scripts/moc_role_projection.py").resolve()

D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
base = Path.home() / ".local/state/anpm/pathways"
assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
assert socket.if_nameindex() == [(1, "lo")]
stage, name = sys.argv[1:3]
assert stage in ("fit", "publish") and name.isalnum()
signatures = {
    p: sha256(Path("scripts", p + ".py").read_bytes()).hexdigest()
    for p in (
        "moc_role_teacher",
        "moc_role_language",
        "moc_role_bridge",
        "moc_role_projection",
        "moc_role_isolation",
    )
}
file = D / (stage + "-" + name + ".json")
assert not file.exists()
if stage == "publish":
    matched = _read(D / ("fit-" + name + ".json"))
    assert signatures == matched["signatures"]
    dst = base
else:
    matched = None
    dst = shutil.copytree(base, C / ("nominate-" + name))
# Use only the affected lesson directories. Rebuild the proofs from scratch.
old = C / "coach"
reference = ram_admission_store(old)
dst = Path(dst)
store = ram_admission_store(dst)
src_files = {}
for i, m in readers(reference):
    id = contract_id(reader_key(i))
    source = reference.lookup_id(id)["provenance"]["source_path"]
    src_files[id] = old / source
assert not list(readers(store)), "do not overwrite an earlier reader"
rows = {}


def run():
    for id, path in src_files.items():
        target = dst / path.relative_to(old)
        target.mkdir(parents=True, exist_ok=True)
        for pf in path.glob("*.json"):
            if pf.name == "qualification.json":
                continue
            dest = target / pf.name
            if dest.exists():
                assert dest.read_bytes() == pf.read_bytes()
            else:
                shutil.copy2(pf, dest)
        x = dict(_read(path / "input.json"), kind="request", store=str(dst))
        reply = teach(x, lambda *a: "NEW")
        print(x["prompt"].splitlines()[0], reply["decision"], reply.get("events"))
        result = infer(x["prompt"], store)
        assert (
            reply["contract_id"] == id
            and result
            and result["answer"] in x["teacher_answer"]
        )
        graph = contract_id(graph_key(result["table"]))
        hashes = [contract_id(store.lookup_id(k)) for k in [id, graph]]
        rows[id] = dict(result=result, hashes=hashes, decision=reply)
        if matched:
            assert rows[id] == matched["rows"][id]
    assert sum(len(m.get("isolated",{})) for i,m in readers(store))==2
    _save(file, dict(rows=rows, store=str(dst), signatures=signatures))


with patch(
    "moc_connected_teacher._complete", side_effect=AssertionError("network blocked")
):
    run()
