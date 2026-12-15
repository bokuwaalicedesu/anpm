"""Measure the hydrated and compact pathway indexes in independent CPython workers."""
import argparse
from contextlib import contextmanager
import gc
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import tracemalloc

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def manifest(folder):
    files = [*folder.glob("*.apm"), *(folder / "context-links").glob("*.acl"),
             *(folder / "context-links").glob("*.bin")]
    return {str(p.relative_to(folder)): checksum(p) for p in sorted(files)}


def released_store_bytes(store_type, folder):
    # Warm the constructor before tracing. Subtract allocations freed by dropping
    # the sole store reference, including Python objects outside the index metric.
    warm = store_type(folder)
    del warm
    gc.collect()
    tracemalloc.start(1)
    store = store_type(folder)
    gc.collect()
    full = tracemalloc.take_snapshot()
    del store
    gc.collect()
    empty = tracemalloc.take_snapshot()
    tracemalloc.stop()
    filters = (tracemalloc.Filter(False, tracemalloc.__file__),)
    return sum(change.size_diff for change in
               full.filter_traces(filters).compare_to(empty.filter_traces(filters), "filename"))


class CheckpointReads:
    """CPython open events on .apm files; filesystem page-cache hits also count."""
    def __init__(self):
        self.events = None
        sys.addaudithook(self.observe)

    def observe(self, name, args):
        if (self.events is not None and name == "open" and isinstance(args[0], str)
                and args[0].endswith(".apm")):
            self.events.append(Path(args[0]).name)

    @contextmanager
    def count(self, result, label):
        self.events = []
        try:
            yield
        finally:
            result[label] = len(self.events)
            self.events = None


def worker(folder, module_directory):
    import moc_ram as ram
    assert Path(ram.__file__).resolve().parent == module_directory
    store_type = ram.RamAdmissions
    released = released_store_bytes(store_type, folder)
    counter, io = CheckpointReads(), {}
    with counter.count(io, "recovery"):
        store = store_type(folder)
    before = store.measure()
    assert not before["checkpoint_errors"] and before["resident_records"] == 12
    with counter.count(io, "first_full_enumeration"):
        full = store.records()
    graph_lookup = getattr(store, "lookup_execution", store.lookup)
    contexts = [row["contract"] for row in full]
    with counter.count(io, "one_execution_lookup_per_contract"):
        for contract, expected in zip(contexts, full, strict=True):
            row = graph_lookup(contract)
            assert row["program"] == expected["program"] and row.get("graph") == expected.get("graph")
    with counter.count(io, "one_full_receipt_lookup_per_contract"):
        for contract, expected in zip(contexts, full, strict=True):
            row = store.lookup(contract)
            assert row == {k: v for k, v in expected.items() if k != "contract"}
    with counter.count(io, "all_full_contract_ID_lookups"):
        for contract, expected in zip(contexts, full, strict=True):
            digest = sha256(ram.encode(contract)).hexdigest()
            assert store.lookup_id(digest) == expected
    assert store.measure()["resident_bytes"] == before["resident_bytes"]
    assert store_type(folder).records() == full
    # Drive the listing method used by each viewer version and distinguish a
    # full validated file read from the compact viewer's contract-prefix read.
    compact = hasattr(store, "lookup_execution")
    with patch.object(ram, "evidence_fields", wraps=ram.evidence_fields) as decode, \
            patch.object(ram.Packed, "read", wraps=ram.Packed.read) as full_read, \
            counter.count(io, "desktop_listing"):
        visible, _ = store.snapshot(include_evidence=False) if compact else store.snapshot()
    listing = dict(receipt_decodes=decode.call_count, full_checkpoint_reads=full_read.call_count,
                   nonempty_receipts_in_view=sum(bool(row["provenance"]) for row in visible))
    assert [r["contract"] for r in visible] == contexts
    assert listing["receipt_decodes"] == (0 if compact else len(full))
    assert listing["full_checkpoint_reads"] == 0
    assert listing["nonempty_receipts_in_view"] == (0 if compact else len(full))

    hot_answer = None
    if hasattr(store, "lookup_execution"):
        from moc_numeric_desktop import AMOUNT_EXAMPLE, evaluate, sections
        questions = sections(AMOUNT_EXAMPLE)
        evaluate(questions, store, backend="native")
        with counter.count(io, "warmed_compound_native_request"):
            actual = evaluate(questions, store, backend="native")
        assert actual["answer"].splitlines() == ["1. 20 litres", "2. 220 litres"]
        assert actual["prepared_plan_hit"] and len(actual["numeric_transfers"]) == 1
        assert actual["numeric_transfers"][0]["value"] == "20"
        hot_answer = dict(answer=actual["answer"], backend=actual["numeric_backend"],
                          transferred_value=actual["numeric_transfers"][0]["value"])
    # Damage only an expendable copy and verify a fresh recovery rejects it.
    with TemporaryDirectory() as damaged:
        oven = next(c for c in contexts if c["operation"] == "explain_dual_scale")
        filename = sha256(ram.encode(oven)).hexdigest() + ".apm"
        target = Path(damaged) / filename
        payload = bytearray((folder / filename).read_bytes())
        payload[-1] ^= 1
        target.write_bytes(payload)
        rejected = store_type(target.parent)
        assert filename in rejected.checkpoint_errors and not rejected.records()

    details = []
    # Use the same function that charges each live entry against the RAM budget.
    for key, entry in store._hot.items():
        record = ram.Packed.read(folder / (key.hex() + ".apm"), key)
        contract = json.loads(record.contract)
        fields = getattr(entry, "_fields", ())
        details.append(dict(id=key.hex(), domain=contract["domain"], operation=contract["operation"],
                            resident_entry_bytes=store._weight(key, entry),
                            resident_contract_json_bytes=len(entry.contract) if "contract" in fields else 0,
                            resident_evidence_bytes=len(entry.provenance) if "provenance" in fields else 0,
                            checkpoint_contract_bytes=len(record.contract),
                            checkpoint_evidence_bytes=len(record.provenance),
                            graph_bytes=len(record.nodes) + len(record.edges)))
    details.sort(key=lambda entry: entry["id"])
    return dict(module_sha256=checksum(Path(ram.__file__)), index_bytes=before["resident_bytes"],
                index_breakdown=before["breakdown"], released_store_bytes=released,
                checkpoint_bytes=before["checkpoint_bytes"], checkpoint_open_events=io,
                public_records_sha256=sha256(ram.encode(full)).hexdigest(),
                full_recovery_match=True, damaged_checkpoint_rejected=True, warmed_native=hot_answer,
                desktop_listing=listing,
                index_bytes_after_inspecting=store.measure()["resident_bytes"],
                entries=details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.store, args.worker.resolve())))
        return
    if not (args.before and args.output):
        parser.error("pass --before with the baseline moc_ram.py directory and --output")
    source = args.store.resolve()
    hashes = manifest(source)
    assert sum(p.endswith(".apm") for p in hashes) == 12
    result = dict(python=sys.version, os=platform.platform(), checkpoints=hashes)
    for name, directory in (("before", args.before.resolve()), ("after", SCRIPTS)):
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "pathways"
            for file in hashes:
                out = dest / file
                out.parent.mkdir(parents=True, exist_ok=True)
                copyfile(source / file, out)
            env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (directory, SCRIPTS))),
                       PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
            cmd = [sys.executable, __file__, "--store", str(dest), "--worker", str(directory)]
            result[name] = json.loads(subprocess.check_output(cmd, text=True, env=env))
            assert manifest(dest) == hashes
    assert manifest(source) == hashes
    old, new = result["before"], result["after"]
    assert old["public_records_sha256"] == new["public_records_sha256"]
    assert old["checkpoint_bytes"] == new["checkpoint_bytes"]
    for left, right in zip(old["entries"], new["entries"], strict=True):
        assert left["id"] == right["id"]
        assert left["graph_bytes"] == right["graph_bytes"]
    result["index_bytes_saved"] = old["index_bytes"] - new["index_bytes"]
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
