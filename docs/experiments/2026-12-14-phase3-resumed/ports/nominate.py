"""Fit screened surface forms in isolation, and apply the same evidence with no live teacher."""

import json
import os
import socket
import shutil
import sys
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_router_text import teach
from moc_two_port_frames import VERSION, parse, handle, replace, inputs, FAMILIES
from moc_two_port_teacher import qualify
from moc_context_links import contract_id
from moc_router_cycle import _save

ROOT = Path(__file__).resolve().parent
BASE = Path.home() / ".local/state/anpm/pathways"
C = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed"
SOURCE = C / "ports" / VERSION
mode, label = sys.argv[1:]
assert mode in ("nominate", "activate") and label.isalnum()
assert (
    socket.if_nameindex() == [(1, "lo")]
    and str(os.getppid()) == os.environ["ANPM_RAM_SUPERVISOR_PID"]
)
report = ROOT / (mode + "-" + label + ".json")
assert not report.exists()
nom = ROOT / ("nominate-" + label + ".json")
files = {
    str(p): sha256(p.read_bytes()).hexdigest()
    for p in Path("scripts").glob("moc_two_port*.py")
}
if mode == "nominate":
    dst = shutil.copytree(BASE, C / ("ports-" + label))
else:
    dst = BASE
    stored = json.loads(nom.read_bytes())
    assert files == stored["files"]
for p in SOURCE.rglob("*.json"):
    target = dst / VERSION / p.relative_to(SOURCE)
    if target.exists():
        assert target.read_bytes() == p.read_bytes()
    else:
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(p, target)
store = ram_admission_store(dst)
results = []


def run(q):
    result = {}

    def noop(*a, **k):
        pass

    return result if handle(q, store, result, noop, noop) else None


with patch(
    "moc_connected_teacher._complete",
    side_effect=AssertionError("No further teacher requests allowed"),
):
    for p in sorted(SOURCE.rglob("input.json")):
        item = dict(json.loads(p.read_bytes()), store=str(dst))
        q = item["prompt"]
        frame = parse(q)
        if mode == "nominate":
            res = qualify(item, store, item["proposed_domain"])
        else:
            prior = next(v for v in stored["rows"] if v["prompt"] == q)
            if not prior.get("hash"):
                results.append(prior)
                continue
            res = teach(item, lambda prompt, labels: item["proposed_domain"])
        row = dict(decision=res, prompt=q)
        print(q[:39], res)
        rec = store.lookup(frame[0])
        if not rec:
            results.append(row)
            continue
        row["hash"] = contract_id(rec)
        n = int(rec["program"][1], 16)
        name = FAMILIES[n // 2]
        slots, ab = inputs(frame, name, n % 2)
        probes = [(9, 18), (7, 14), (3, 22), (15, 53), (4, 87), (21, 31)]
        if name == "power_digit":
            probes.extend([(5, 11), (2, 12), (6, 13), (11, 1), (16, 7), (9, 2)])
        for a, b in [ab, *probes]:
            new = replace(q, slots, (a, b))
            r = run(new)
            y = (
                ("$%d.00" % (a * b + a))
                if name == "BOTH"
                else str(
                    pow(a, b, 10) if name == "power_digit" else max(range(a, b, a))
                )
            )
            assert r and r["answer"] == y and r["decode_rows"] == r["prompt_rows"] == 0
            for v in ("Do not " + new, new + " Explain.", new + " Use 7 instead."):
                assert run(v) is None
        row.update(positive_checks=len(probes) + 1, guard_checks=3 * (len(probes) + 1))
        results.append(row)
if mode == "activate":
    assert [r.get("hash") for r in results] == [r.get("hash") for r in stored["rows"]]
_save(report, dict(rows=results, files=files, store=str(dst)))
