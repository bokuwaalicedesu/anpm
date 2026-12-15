"""Score and activate coached price links without sending an answer key."""

import os, socket, json, shutil, sys
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
import moc_two_port_frames as numeric
import moc_fixed_price as written
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_context_links import contract_id
from moc_router_text import teach

D = Path(__file__).resolve().parent
study = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed"
BASE = Path.home() / ".local/state/anpm/pathways"
mode = sys.argv[1]
assert mode in ("promote", "nominate")
assert (
    socket.if_nameindex() == [(1, "lo")]
    and str(os.getppid()) == os.environ["ANPM_RAM_SUPERVISOR_PID"]
)
out = D / (mode + ".json")
assert not out.exists()
sign = {
    p: sha256(Path("scripts", p).read_bytes()).hexdigest()
    for p in ("moc_two_port_teacher.py", "moc_two_port_frames.py", "moc_fixed_price.py")
}
if mode == "nominate":
    dst = shutil.copytree(BASE, study / "reprice")
else:
    dst = BASE
    meta = json.loads((D / "nominate.json").read_bytes())
    assert meta["signatures"] == sign
src = study / "relative" / numeric.VERSION
for p in src.rglob("*.json"):
    f = dst / numeric.VERSION / p.relative_to(src)
    if f.exists():
        assert f.read_bytes() == p.read_bytes()
    else:
        f.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(p, f)
store = ram_admission_store(dst)
rows = []


def noop(*a, **k):
    pass


with patch(
    "moc_connected_teacher._complete",
    side_effect=AssertionError("Must have no teacher"),
):
    for p in sorted(src.rglob("input.json")):
        item = dict(json.loads(p.read_bytes()), store=str(dst))
        q = item["prompt"]
        reader = numeric if numeric.parse(q) else written
        parsed = reader.parse(q)
        proposed = teach(item, lambda q, labels: item["proposed_domain"])
        print(q[:35], proposed["decision"])
        assert proposed["decision"] == "admitted"
        record = store.lookup(parsed[0])
        program = record["program"]
        if reader is written:
            price = parsed[1]
            k = bytes.fromhex(program[1])[1]
        else:
            slots, vals = numeric.inputs(parsed, "BOTH", int(program[1], 16) % 2)
            price, k = slots[0], vals[1]
        row = {
            "prompt": q,
            "record_hash": contract_id(record),
            "decision": proposed,
            "checks": [],
        }
        for y in [1, 17, 27, 52, 839, 10115]:
            text = q[: price.start()] + str(y) + q[price.end() :]
            response = {}
            assert reader.handle(text, store, response, noop, noop)
            assert response["answer"] == "$%d.00" % (y * (1 + k))
            row["checks"].append(dict(prompt=text, answer=response["answer"]))
            for variant in (text + " Add tax.", text + " Why?", text.replace("$", "€")):
                assert not reader.handle(variant, store, {}, noop, noop)
        rows.append(row)
assert len(rows) == 5
if mode == "promote":
    assert rows == meta["rows"]
_save(out, dict(signatures=sign, store=str(dst), rows=rows))
