"""Rebuild the three approved role families with the current teaching code."""

import os
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from tempfile import TemporaryDirectory
import socket
import tarfile
from moc_admission import ram_admission_store
from moc_context_links import contract_id
from moc_router_cycle import _read
from moc_router_text import teach
from moc_role_projection import infer, VERSION, readers, reader_key, parse

assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
assert socket.if_nameindex() == [(1, "lo")]
D = Path(__file__).resolve().parent


def unpack(receipt, store):
    archive = D / receipt / "inkling.tar.gz"
    assert (
        sha256(archive.read_bytes()).hexdigest()
        == _read(D / receipt / "cost.json")["sha"]
    )
    source = []
    with tarfile.open(archive, "r:gz") as files:
        for entry in files.getmembers():
            if not entry.isfile():
                continue
            path = Path(entry.name)
            if path.parts[0] != VERSION or path.name == "qualification.json":
                continue
            dest = (store.path / path).resolve()
            assert (
                entry.size < 5_000_000
                and dest.is_relative_to(store.path)
                and not dest.exists()
            )
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(files.extractfile(entry).read())
            if dest.name == "input.json":
                source.append(_read(dest))
    return source


def rebuild(path):
    store = ram_admission_store(path)
    inputs = unpack("isolation", store)
    rows = _read(D / "isolation/publish-fourth.json")["rows"]
    reproduced = set()

    def one(item, targets):
        ans = teach(dict(item, store=str(path), kind="request"), lambda *a: "NEW")
        assert ans["decision"] == "admitted"
        record = infer(item["prompt"], store)
        assert record and record["answer"] in item["teacher_answer"]
        for key, h in targets.items():
            assert h == contract_id(store.lookup_id(key))
            reproduced.add(key)

    for slot in range(len(rows)):
        key = contract_id(reader_key(slot))
        expected = rows[key]
        f = expected["result"]
        found = [
            a for a in inputs if all(f[k] == v for k, v in parse(a["prompt"]).items())
        ]
        assert len(found) == 1
        one(found[0], dict(zip([key, f["graph_contract_id"]], expected["hashes"])))
    unpack("comparison", store)
    item = _read(D / "comparison/worker.json")["feedback"]
    one(item, _read(D / "comparison/promotion.json")["record"])
    assert len(list(readers(store))) == 10 and len(reproduced) == 12
    print(
        "Verified",
        len(reproduced),
        "record digests including source evidence, from scratch without teacher calls.",
    )


with (
    TemporaryDirectory() as d,
    patch("moc_connected_teacher._complete", side_effect=AssertionError("no calls")),
):
    rebuild(Path(d))
