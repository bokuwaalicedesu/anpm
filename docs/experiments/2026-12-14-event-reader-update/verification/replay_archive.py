"""Rebuild the learned extensions using the archived receipts and two original checkpoints."""

import json
import os
from pathlib import Path
import shutil
import socket
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_context_links import contract_id
from moc_event_scope import infer
from moc_event_update_teacher import qualify, folder_for, VERSION
from moc_router_cycle import _read
from rebuild import STUDY, signature, STAMP


def replay():
    assert socket.if_nameindex() == [(1, "lo")] and os.getenv(
        "ANPM_RAM_SUPERVISOR_PID"
    ) == str(os.getppid())
    frozen = _read(STAMP)
    training = STUDY / "training"
    saved = training / "native.tar.gz"
    assert signature(saved) == _read(training / "cost.json")["sha256"]
    with TemporaryDirectory() as tmp, tarfile.open(saved) as archive:
        dst = Path(tmp)
        store_path = shutil.copytree(
            STUDY / "verification/original-reader", dst / "store"
        )
        prefix = frozen["candidate"] + "/"
        for f in archive.getmembers():
            parts = Path(f.name).parts
            if not f.name.startswith(prefix) or len(parts) < 3 or parts[1] != VERSION:
                continue
            if parts[-1] == "proof.json":
                continue
            target = (store_path / Path(*parts[1:])).resolve()
            assert (
                target.is_relative_to(store_path)
                and f.isfile()
                and target.suffix == ".json"
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.extractfile(f).read())
        worker = json.loads(
            archive.extractfile(frozen["candidate"] + "-worker.json").read()
        )
        items = {r["id"]: r for r in worker["rows"].values()}
        store = ram_admission_store(store_path)
        with patch(
            "moc_connected_teacher._complete",
            side_effect=AssertionError("Disconnected"),
        ):
            for s in worker["summary"]["items"]:
                item = items[s["id"]]
                row = qualify(item, store, item["proposed_domain"])
                digest = row["contract_id"]
                assert row["decision"] == "admitted" and digest == s["contract_id"]
                assert (
                    signature(store_path / (digest + ".apm"))
                    == frozen["ids"][digest]["checkpoint"]
                )
                assert (
                    contract_id(_read(folder_for(store, item) / "proof.json"))
                    == frozen["ids"][digest]["proof"]
                )
        values = {
            r["id"]: infer(r["prompt"], store)["answer"]
            for r in _read(STUDY / "evaluation/target.json")
        }
        assert len(values) == 6 and len(list(store_path.glob("*.apm"))) == 6
        print(
            "All four checkpoint and proof digests reproduced. Six local answers:",
            values,
        )


if __name__ == "__main__":
    replay()
