"""Rebuild the nominated graph from native receipts before publishing to the growing store."""

import os, socket, sys, shutil, tarfile
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from unittest.mock import patch
from moc_router_cycle import _read, _save
from moc_admission import ram_admission_store
from moc_context_links import contract_id
from moc_event_scope import key, select_key, evaluate, unpack
from moc_event_teacher import qualify


def checked(result, source, expected):
    assert result and result["decision"] == "admitted", result
    actual = {
        contract_id(k): contract_id(source.lookup_id(contract_id(k)))
        for k in (key(), select_key())
    }
    assert actual == expected
    return actual


def main(stage, nominated):
    assert os.environ.get("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    assert socket.if_nameindex() == [(1, "lo")]
    directory = Path(__file__).resolve().parent
    study = directory.parent
    personal = Path.home() / ".local/state/anpm/pathways"
    source = ram_admission_store(nominated)
    eid = contract_id(key())
    sid = contract_id(select_key())
    existing = source.lookup_id(eid)
    target_ids = {i: contract_id(source.lookup_id(i)) for i in (eid, sid)}
    root = existing["provenance"]["source_path"]
    assert not Path(root).is_absolute() and (nominated / root).resolve().is_relative_to(
        nominated
    )
    item = _read(study / "training/worker.json")["feedback"]
    prompt = item["prompt"]
    model = unpack(existing["program"])
    assert evaluate(prompt, model)["value"] == "Iris"
    for f in [nominated / root / "qualification.json"]:
        assert contract_id(_read(f)) == existing["provenance"]["proof"]
    digests = {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in [
            Path("scripts", s + ".py")
            for s in (
                "moc_event_scope",
                "moc_event_teacher",
                "moc_event_paraphrases",
                "moc_client",
                "moc_router_text",
            )
        ]
    }
    expected = dict(source=str(nominated), ids=target_ids, digests=digests)

    def install(dst):
        store = ram_admission_store(dst)
        assert store.lookup_id(eid) is None and store.lookup_id(sid) is None
        proof_dir = dst / root
        for p in (nominated / root).rglob("*.json"):
            if p.name == "qualification.json":
                continue
            dest = proof_dir / p.relative_to(nominated / root)
            if dest.exists():
                assert dest.read_bytes() == p.read_bytes()
            else:
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copy2(p, dest)
        decision = qualify(item, store, None)
        checked(decision, store, target_ids)

    name = directory / "nomination.json"
    with patch(
        "moc_connected_teacher._complete",
        side_effect=AssertionError("No new teacher calls"),
    ):
        with TemporaryDirectory() as temp:
            install(Path(temp))
        if stage == "verify":
            _save(name, expected)
        elif stage == "publish":
            assert expected == _read(name)
            install(personal)
            _save(directory / "published.json", expected)
        else:
            raise ValueError(stage)
    print(stage, list(target_ids))


def verify_archive():
    """Recreate both admitted records using only the archived research evidence."""
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    assert socket.if_nameindex() == [(1, "lo")]
    study = Path(__file__).resolve().parents[1]
    archive = study / "training/native.tar.gz"
    assert sha256(archive.read_bytes()).hexdigest() == _read(study / "training/cost.json")["sha256"]
    nomination = _read(study / "verification/nomination.json")
    prefix = Path(nomination["source"]).name
    teacher_input = _read(study / "training/worker.json")["feedback"]
    with TemporaryDirectory() as temp, tarfile.open(archive, "r:gz") as records:
        dst = Path(temp).resolve()
        for member in records.getmembers():
            path = Path(member.name)
            if path.parts[:2] != (prefix, "event-order.v1") or path.name == "qualification.json":
                continue
            target = (dst / Path(*path.parts[1:])).resolve()
            assert target.is_relative_to(dst) and member.isfile() and target.suffix == ".json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(records.extractfile(member).read())
        store = ram_admission_store(dst)
        with patch("moc_connected_teacher._complete", side_effect=AssertionError("No teacher available")):
            result = qualify(teacher_input, store, None)
        verified = checked(result, store, nomination["ids"])
    print("Verified both record digests from the archived native receipts", verified)


if __name__ == "__main__":
    if sys.argv[1:] == ["archive"]:
        verify_archive()
    else:
        main(sys.argv[1], Path(sys.argv[2]).expanduser().resolve())
