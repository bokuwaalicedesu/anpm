"""Inventory the portable learned state and account for each byte of two equivalent graph images."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_sleep import ENTRY, HEADER, discover, load_roots, pack
from moc_sleep_generation import source_identity

ORIGINAL = HERE.parent / "2026-12-12-direct-consolidation"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def decode_directory(blob):
    count, bank_bytes = HEADER.unpack_from(blob)
    start = HEADER.size + count * ENTRY.size + bank_bytes
    rows = list(ENTRY.iter_unpack(blob[HEADER.size:HEADER.size + count * ENTRY.size]))
    return {key.hex(): (rows[i+1][1] if i+1 < len(rows) else len(blob)-start)-offset
            for i,(key, offset, _) in enumerate(rows)}

def main():
    archive = ORIGINAL / "serving-seed.tar.gz"
    with TemporaryDirectory(prefix="anpm-graph-inventory-") as work:
        folder = Path(work)
        with tarfile.open(archive) as seed:
            seed.extractall(folder,filter="data")
        roots = load_roots(folder)
        groups = discover(roots)
        canonical = {}
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                canonical[f.relative_to(folder).as_posix()] = f.stat().st_size
        canonical_bytes = sum(canonical.values())
        report = dict(source=source_identity(folder), seed_sha256=digest(archive.read_bytes()),
                      canonical_portable_files=canonical, canonical_portable_bytes=canonical_bytes, layouts={})
        for name, helpers in [("local", ()), ("shared", ("percentage_amount","rate_fraction"))]:
            blob, charges = pack(roots, groups, helpers)
            directory = decode_directory(blob)
            assert sum(directory.values()) == charges["program_payload"]
            assert len(blob) == sum(charges[k] for k in ("header","directory","helper_bank","program_payload"))
            report["layouts"][name] = dict(graph_bytes=len(blob), sha256=digest(blob), **charges, root_payload_bytes=directory)
            if name == "shared":
                assert blob == (ORIGINAL / "selected-arena.bin").read_bytes()
        local, shared = (report["layouts"][arm] for arm in ("local", "shared"))
        report["changed_roots"] = [dict(domain=root.contract["domain"], operation=root.contract["operation"],
                                       local_bytes=local["root_payload_bytes"][root.key.hex()],
                                       shared_bytes=shared["root_payload_bytes"][root.key.hex()])
                                   for root in roots if local["root_payload_bytes"][root.key.hex()] != shared["root_payload_bytes"][root.key.hex()]]
        expected = json.loads((ORIGINAL/"decision.json").read_bytes())
        assert expected["source"] == report["source"] and expected["selected_arena_sha256"] == shared["sha256"]
        print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
