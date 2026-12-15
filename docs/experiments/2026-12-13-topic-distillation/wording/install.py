"""Replay pinned evidence offline. Confirm both hashes before configuring the durable serving route."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

from moc_purchase_wording import FOLDER
from moc_purchase_wording_teach import replay
from moc_ram import encode

HERE = Path(__file__).resolve().parent
cli = argparse.ArgumentParser()
cli.add_argument("--store", required=True, type=Path)
cli.add_argument("--receipt", required=True, type=Path)
args = cli.parse_args()
freeze = json.loads((HERE / "candidate-freeze.json").read_bytes())
bundle = HERE / "reserve-scaffold" / FOLDER


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def checkpoints(folder):
    return {p.name: digest(p) for p in sorted(folder.glob("*.apm"))}


if not freeze["development_gate"] or digest(bundle / "active.json") != freeze["active_sha256"]:
    raise ValueError("Frozen candidate evidence required")
before = checkpoints(args.store)
if not before:
    raise ValueError("Destination has no verified arithmetic checkpoints")
target = args.store / FOLDER / "active.json"
existing = json.loads(target.read_bytes())["records"] if target.exists() else {}
expected = json.loads((bundle / "active.json").read_bytes())["records"]
for key in expected:
    if key in existing and existing[key] != expected[key]:
        raise ValueError("Destination has distinct wording for this graph; staged merge needs qualification")
calls = []


def deny(*a, **kw):
    calls.append(True)
    raise RuntimeError("Teacher contact during evidence replay")


steps = []
# Destination publication is one atomic replacement when all observed jobs reproduce the qualified union.
# Stage in a private copy of just the original verified inputs needed for this study.
from tempfile import TemporaryDirectory
from moc_induced_teaching import active_records
from moc_teaching_loop import _where
from moc_induced_teaching import CLAIM
from moc_admission import ram_admission_store
from moc_router_cycle import _lock, _save
from moc_ram_guard import guarded_training

with TemporaryDirectory() as tmp, patch("moc_induced_teaching.request_teacher", side_effect=deny):
    tmp = Path(tmp)
    source_records = active_records(ram_admission_store(args.store))
    namespace = "example-induction-v1"
    (tmp / namespace / "jobs").mkdir(parents=True)
    shutil.copy2(args.store / namespace / "catalog.json", tmp / namespace / "catalog.json")
    for row in source_records:
        if row["id"] not in expected:
            continue
        gid = row["id"]
        shutil.copy2(args.store / (gid + ".apm"), tmp / (gid + ".apm"))
        _, claim = _where(args.store, CLAIM, gid)
        shutil.copytree(claim, tmp / claim.relative_to(args.store))
        job = args.store / namespace / "jobs" / row["lesson_id"]
        shutil.copytree(job, tmp / namespace / "jobs" / row["lesson_id"])
    for lesson_id, recorded in freeze["lesson_receipts"].items():
        path = bundle / "jobs" / lesson_id / "result.json"
        if digest(path) != recorded:
            raise ValueError("Frozen observation receipt differs")
        result = replay(tmp, bundle, lesson_id)
        steps.append(dict(lesson_id=lesson_id, accepted=len(result["accepted"]), status=result["status"]))
    staged = tmp / FOLDER / "active.json"
    if digest(staged) != freeze["active_sha256"]:
        raise ValueError("Reproduced independent jobs differ from qualified wording artifact")
    with _lock(args.store / FOLDER / "publish.lock"), guarded_training() as guard:
        previous = json.loads(target.read_bytes()) if target.exists() else None
        if previous and sha256(encode(previous["records"])).hexdigest() != previous["sha256"]:
            raise ValueError("Corrupt destination catalog")
        merged = dict(previous["records"]) if previous else {}
        if any(k in merged and merged[k] != v for k, v in expected.items()):
            raise ValueError("Destination conflict")
        guard.check()
        for step in steps:
            folder = step["lesson_id"]
            donor = tmp / FOLDER / "jobs" / folder
            dest = args.store / FOLDER / "jobs" / folder
            for f in sorted(donor.glob("*.json")):
                data = json.loads(f.read_bytes())
                out = dest / f.name
                if out.exists() and json.loads(out.read_bytes()) != data:
                    raise ValueError("Conflicting observation")
                if not out.exists():
                    _save(out, data)
        guard.check()
        merged.update(expected)
        if not previous or previous["records"] != merged:
            _save(
                target,
                dict(
                    version=json.loads(staged.read_bytes())["version"],
                    records=merged,
                    sha256=sha256(encode(merged)).hexdigest(),
                ),
            )
after = checkpoints(args.store)
if before != after:
    raise ValueError("Unexpected underlying graph changes during transfer")
with args.receipt.open("x") as f:
    json.dump(
        dict(
            store=str(args.store),
            completed=steps,
            foreground_teacher_calls=len(calls),
            prior_sha256=sha256(encode(existing)).hexdigest(),
            applicable_artifact_sha256=digest(target),
            graph_count=len(after),
            all_existing_checkpoint_hashes_preserved=True,
        ),
        f,
        indent=2,
    )
print(
    "Replayed",
    len(steps),
    "jobs;",
    len(after),
    "checkpoints preserved;",
    len(calls),
    "teacher calls",
    flush=True,
)
