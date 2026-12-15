"""Pre-holdout development gate for a copied store with acquired wording in its normal location."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from moc_induced_teaching import active_records
from moc_admission import ram_admission_store
from moc_portable_answers import offline_answer
from moc_purchase_wording import FOLDER
from moc_purchase_wording_teach import _variant

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent.parent / "2026-12-13-example-induction"
PROJECT = HERE.parents[3]
cli = argparse.ArgumentParser()
cli.add_argument("candidate", type=Path)
cli.add_argument("--out", type=Path, default=HERE / "candidate-freeze.json")
args = cli.parse_args()
store = ram_admission_store(args.candidate)
panel = json.loads((PREVIOUS / "panel.json").read_bytes())
(src,) = (r for r in active_records(store) if "tessel" in r["aliases"])
results = []
for case in [*panel["supported"], *panel["controls"]]:
    result = offline_answer(store, case["prompt"])
    valid = (
        (
            result["outputs"].get("subtotal_cents") == case["total_cents"]
            and result["outputs"].get("quantity") == case["items"]
            and len(result["pathways"]) == 2
            and result["pathways"][0]["graph_id"] == src["id"]
        )
        if "items" in case
        else result["status"] == "deferred"
    )
    results.append(dict(case=case, valid=valid, observed=result))
variants = []
for case in panel["supported"][-2:]:
    probe = _variant(case["prompt"], src["aliases"], {"item"}, 21)
    shape, positive, negative, cents = probe
    for which, prompt in [("positive", positive), ("negative", negative)]:
        row = offline_answer(store, prompt)
        ok = (
            row["status"] == "deferred"
            if which == "negative"
            else row["outputs"].get("quantity") == 147 and row["outputs"].get("subtotal_cents") == 147 * cents
        )
        variants.append(dict(prompt=prompt, mode=which, valid=ok, response=row))
# Independently recombine clauses from the initial two teacher-verified sources.
combined = "What will I pay? One loose item is $0.47. If I take 12 tessels."
local = offline_answer(store, combined)
composition = dict(
    prompt=combined,
    response=local,
    valid=local["outputs"].get("subtotal_cents") == 3948
    and local.get("wording", {}).get("method") == "composed learned clauses",
)
active = store.path / FOLDER / "active.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


files = [
    PROJECT / "scripts" / f
    for f in (
        "moc_purchase_wording.py",
        "moc_purchase_wording_teach.py",
        "moc_portable_answers.py",
        "moc_portable_server.py",
    )
]
frozen = {f.name: digest(f) for f in files}
ok = all(r["valid"] for r in [*results, *variants, composition])
record = dict(
    frozen_utc=datetime.now(timezone.utc).isoformat(),
    store=str(store.path),
    development_gate=ok,
    code_sha256=frozen,
    active_sha256=digest(active),
    caselog=results,
    changed_numbers=variants,
    composition=composition,
    lesson_receipts={
        p.parent.name: digest(p) for p in sorted((active.parent / "jobs").glob("*/result.json"))
    },
)
with args.out.open("x") as f:
    json.dump(record, f, indent=2)
print(
    "development",
    sum(r["valid"] for r in results),
    "/",
    len(results),
    "new values + scopes",
    sum(r["valid"] for r in variants),
    "/",
    len(variants),
    "novel composition",
    composition["valid"],
    "active artifact",
    record["active_sha256"],
)
if not ok:
    raise SystemExit(1)
