"""Issue the cached new lessons, or activate the identical, verified readers."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from unittest.mock import patch
from moc_discrete_teacher import VERSION, qualify
from moc_discrete_relation import key, unpack
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_context_links import contract_id

D = Path(__file__).resolve().parent
ROOT = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed"
SOURCE = ROOT / "integers" / VERSION
mode = sys.argv[1]
assert mode in ("nominate", "activate")
assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
assert socket.if_nameindex() == [(1, "lo")]
files = {
    str(p): sha256(p.read_bytes()).hexdigest()
    for p in sorted(Path("scripts").glob("moc_discrete_*.py"))
}
target = ROOT / "integers-nominated"
if mode == "nominate":
    if not target.exists():
        shutil.copytree(ROOT / "170-177" / "before", target)
else:
    nomination = json.loads((D / "nominate.json").read_text())
    assert files == nomination["files"]
    target = Path.home() / ".local/state/anpm/pathways"
for f in SOURCE.rglob("*.json"):
    p = target / VERSION / f.relative_to(SOURCE)
    if p.exists():
        assert p.read_bytes() == f.read_bytes()
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, p)
store = ram_admission_store(target)
out = dict(files=files, store=str(target), results={})
with patch(
    "moc_connected_teacher._complete",
    side_effect=AssertionError("Must use signed receipts"),
):
    for n, family in ((131, "multiple"), (145, "power_digit")):
        row = json.loads(next(D.parent.glob(f"*/batch/row-{n}.json")).read_bytes())
        item = dict(row["review"], store=str(target))
        if store.lookup(key(family)):
            decision = dict(decision="already admitted")
        elif mode == "activate":
            from moc_router_text import teach

            decision = teach(item, lambda prompt, labels: item["proposed_domain"])
        else:
            decision = qualify(item, store, item["proposed_domain"])
        print(n, decision)
        rec = store.lookup(key(family))
        assert rec and rec["provenance"]["teacher_request_id"] == item["teacher_id"]
        h = contract_id(rec)
        if mode == "activate":
            assert h == nomination["results"][str(n)]["hash"]
        vocab = unpack(family, rec["program"])
        print(vocab)
        out["results"][str(n)] = {"decision": decision, "hash": h, "vocab": vocab}
_save(D / (mode + ".json"), out)
