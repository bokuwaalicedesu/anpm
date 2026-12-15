"""Measure the two counters shown by Memory on the same reopened records."""
import argparse
import hashlib
import json
from pathlib import Path

from moc_packed_index import PackedIndex
from moc_ram import RamAdmissions


def measure(directory):
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted(directory.glob("*.apm"))}
    store = RamAdmissions(directory)
    rows, python = store.snapshot(include_evidence=False, scene_disk=True)
    packed = PackedIndex(store).measure()
    assert len(rows) == len(before) == packed["records"]
    assert sum(python["breakdown"].values()) == python["resident_bytes"]
    assert (packed["header_bytes"] + packed["directory_bytes"]
            + packed["payload_bytes"] == packed["native_requested_bytes"])
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(directory.glob("*.apm"))}
    if before != after:
        raise RuntimeError("The committed pathways changed during this measurement.")
    return dict(directory=str(directory), record_count=len(before), records=before,
                python=python, packed=packed,
                difference_bytes=python["resident_bytes"]-packed["native_requested_bytes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = measure(args.store)
    with args.output.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(result["record_count"], result["packed"], result["python"]["breakdown"])
