"""Reproduce nominations with model calls blocked, using the native evidence only."""

from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import shutil
import sys
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_context_links import contract_id
from moc_router_cycle import _save
from moc_router_text import teach
from moc_role_projection import infer, VERSION, readers

D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
BASE = Path.home() / ".local/state/anpm/pathways"
assert os.environ.get("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
assert socket.if_nameindex() == [(1, "lo")]
cmd, name = sys.argv[1:3]
assert name.isalnum() and cmd in ("fit", "publish")
digests = {
    str(f): sha256(f.read_bytes()).hexdigest()
    for f in Path("scripts").glob("moc_role_*.py")
}
nom = D / ("fit-" + name + ".json")
out = D / (cmd + "-" + name + ".json")
assert not out.exists()
if cmd == "publish":
    prior = json.loads(nom.read_bytes())
    assert prior["digests"] == digests
    dst = BASE
else:
    dst = shutil.copytree(BASE, C / ("nominate-" + name))
src = C / "evidence"
for p in (src / VERSION).rglob("*.json"):
    dest = dst / p.relative_to(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        assert p.read_bytes() == dest.read_bytes()
    else:
        shutil.copy2(p, dest)


def run():
    store = ram_admission_store(dst)
    rows = {}
    for f in sorted((src / VERSION).rglob("input.json")):
        item = dict(json.loads(f.read_text()), store=str(dst), kind="request")
        dec = teach(item, lambda *args: "NEW")
        print(dec)
        q = item["prompt"]
        res = infer(q, store)
        assert res and res["answer"] in item["teacher_answer"]
        record = lambda k: contract_id(store.lookup_id(res[k]))
        rows[q] = dict(
            result=res,
            decision=dec,
            reader=record("reader_contract_id"),
            graph=record("graph_contract_id"),
        )
    for n, v in readers(store):
        print(n, v["topic"], v["table"], v["transform"])
    if cmd == "publish":
        assert rows == prior["rows"]
    _save(out, dict(rows=rows, digests=digests, store=str(dst)))


with patch(
    "moc_connected_teacher._complete",
    side_effect=AssertionError("No new teacher calls"),
):
    run()
