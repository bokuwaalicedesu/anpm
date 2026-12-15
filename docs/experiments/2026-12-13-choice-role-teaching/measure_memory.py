"""Compare compact serving bytes and count durable proof separately."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
from inkling import save_report
from moc_packed_index import PackedIndex
from moc_ram import RamAdmissions


def measure(root):
    store = RamAdmissions(root)
    packed = PackedIndex(store).measure()
    _, ram = store.snapshot(include_evidence=False)
    checksums = {p.name: sha256(p.read_bytes()).hexdigest() for p in root.glob("*.apm")}
    journal = root / "router-teaching-v1"
    return {
        "top_level_checkpoints": checksums,
        "packed_index_bytes": packed["native_requested_bytes"],
        "packed_payload_bytes": packed["payload_bytes"],
        "resident_python_pathway_store_bytes": ram["resident_bytes"],
        "checkpoint_bytes": ram["checkpoint_bytes"],
        "graph_nodes": ram["graph_nodes"],
        "graph_edges": ram["graph_edges"],
        "context_links_file_bytes": sum(f.stat().st_size for f in (root / "context-links").rglob("*") if f.is_file()),
        "teaching_journal_apparent_bytes": sum(f.stat().st_size for f in journal.rglob("*") if f.is_file()),
        "scope": "Native serving index excludes Python process, context-link store, hosting services and teacher evidence.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    before, after = measure(args.before), measure(args.after)
    old = before["top_level_checkpoints"]
    new = after["top_level_checkpoints"]
    save_report(args.out, {
        "before": before, "after": after,
        "delta_bytes": {key: after[key] - value for key, value in before.items() if key.endswith("bytes")},
        "added": sorted(new.keys() - old.keys()),
        "changed": sorted(key for key in old if key in new and old[key] != new[key]),
        "removed": sorted(old.keys() - new.keys()),
    })


if __name__ == "__main__":
    main()
