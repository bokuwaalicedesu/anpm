"""Requalify all four lessons from the frozen evidence before adding them to personal memory."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import socket
from tempfile import TemporaryDirectory
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_context_links import contract_id, resolve
from moc_event_scope import key
from moc_event_update_teacher import folder_for, qualify
from moc_event_updates import ROLE, INPUT, OUTPUT
from moc_router_cycle import _read, _save
from moc_ram_guard import require_headroom

STUDY = Path(__file__).resolve().parents[1]
SERIES = Path.home() / ".cache/anpm/study" / STUDY.name
PERSONAL = Path.home() / ".local/state/anpm/pathways"
STAMP = STUDY / "verification/nominee.json"


def signature(path):
    return sha256(path.read_bytes()).hexdigest()


def seed_receipts(origin, dst):
    for f in origin.glob("*.json"):
        if f.name == "proof.json":
            continue
        target = dst / f.name
        if target.exists():
            assert signature(target) == signature(f)
        else:
            target.parent.mkdir(exist_ok=True, parents=True)
            _save(target, _read(f))


def rebuild(dest, nominee, worker):
    store = ram_admission_store(dest)
    reference = ram_admission_store(nominee)
    items = {r["id"]: r for r in worker["rows"].values()}
    records = {}
    for summary in worker["summary"]["items"]:
        assert summary["decision"] == "admitted", summary
        obs = items[summary["id"]]
        receipt_id = summary["contract_id"]
        expected = reference.lookup_id(receipt_id)
        assert expected["provenance"]["teacher_request_id"] == obs["teacher_id"]
        folder = folder_for(store, obs)
        source = folder_for(reference, obs)
        assert (
            contract_id(_read(source / "proof.json")) == expected["provenance"]["proof"]
        )
        existing = store.lookup_id(receipt_id)
        has_edge = resolve(dest, key(), ROLE, expected["contract"], INPUT, OUTPUT)
        if existing is not None and has_edge:
            assert existing == expected
            assert (
                contract_id(_read(folder / "proof.json"))
                == expected["provenance"]["proof"]
            )
        else:
            seed_receipts(source, folder)
            result = qualify(obs, store, obs.get("proposed_domain"))
            assert (
                result
                and result["decision"] == "admitted"
                and result["contract_id"] == receipt_id
            ), result
            assert store.lookup_id(receipt_id) == expected
            assert resolve(dest, key(), ROLE, expected["contract"], INPUT, OUTPUT)
        records[receipt_id] = dict(
            checkpoint=signature(dest / (receipt_id + ".apm")),
            proof=contract_id(_read(folder / "proof.json")),
        )
    return records


def exercise(action, nominee):
    assert socket.if_nameindex() == [(1, "lo")] and os.getenv(
        "ANPM_RAM_SUPERVISOR_PID"
    ) == str(os.getppid())
    require_headroom()
    before = SERIES / "eval-before"
    worker = _read(STUDY / "training" / (nominee.name + "-worker.json"))
    with (
        TemporaryDirectory() as tmp,
        patch(
            "moc_connected_teacher._complete",
            side_effect=AssertionError("Disconnected"),
        ),
    ):
        dest = shutil.copytree(before, Path(tmp) / "pathways")
        records = rebuild(dest, nominee, worker)
        base = {p.name: signature(p) for p in before.glob("*.apm")}
        candidate = {p.name: signature(p) for p in nominee.glob("*.apm")}
        new = set(candidate) - set(base)
        assert new == {i + ".apm" for i in records}
        assert all(candidate[k] == digest for k, digest in base.items())
        assert all(signature(dest / p) == h for p, h in candidate.items())
        frozen = dict(
            candidate=nominee.name,
            ids=records,
            starting_records=len(base),
            ending_records=len(candidate),
            teacher_positions_rebuild=0,
        )
        if action == "verify":
            _save(STAMP, frozen)
            print("Verified", frozen)
            return
        assert _read(STAMP) == frozen
        assert all(
            (PERSONAL / p).is_file() and signature(PERSONAL / p) == h
            for p, h in base.items()
        )
        assert rebuild(PERSONAL, nominee, worker) == records
        assert all(signature(PERSONAL / p) == h for p, h in base.items())
        _save(STUDY / "verification/personal.json", frozen)
        print("Published", records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("verify", "publish"))
    cli.add_argument("nominee", type=Path)
    args = cli.parse_args()
    exercise(args.action, args.nominee.resolve())
