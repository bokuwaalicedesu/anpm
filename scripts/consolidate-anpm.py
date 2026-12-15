"""Scan an ANPM store read-only and report candidate layouts. No inference or publication."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import os

from moc_sleep_priority import plan_scan, trace_uses
from moc_ram_guard import guarded_training
from moc_sleep import MAX_CANDIDATES, candidates, describe, discover, load_roots, pack


def revision(path):
    result = {}
    for file in path.glob("*.apm"):
        stat = file.stat()
        result[file.name] = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return result


def scan(source, check):
    if not source.is_dir():
        raise ValueError("Choose an existing checkpoint directory (an empty directory is valid).")
    version = revision(source)
    roots = load_roots(source, check)
    if revision(source) != version:
        raise RuntimeError("Checkpoint records changed during the scan. Retry on the new generation.")
    heat = trace_uses(source, check)
    queue = plan_scan(roots, source, heat)
    order = [row["contract"] for row in queue["roots"]]
    groups = discover(roots, check, priority={key:i for i,key in enumerate(order)})
    arrangements = []
    identities = set()
    for names, nested in candidates(groups):
        check()
        blob, charges = pack(roots, groups, names, nested)
        ident = sha256(blob).hexdigest()
        if ident in identities:
            continue
        identities.add(ident)
        arrangements.append(
            dict(
                helpers=list(names),
                nested=nested,
                packed_bytes=len(blob),
                payload_sha256=ident,
                charges=charges,
            )
        )
    smallest = min(arrangements, key=lambda r: (r["packed_bytes"], len(r["helpers"])))
    return dict(
        mode="read-only structural scan",
        published=False,
        source_records=len(roots),
        qualified_numeric_roots=sum(bool(r.pattern) for r in roots),
        source_revision={k: list(v) for k, v in sorted(version.items())},
        scan_order=order, scan_priority=queue,
        discovered=describe(groups),
        candidates=arrangements,
        candidate_limit=MAX_CANDIDATES,
        smallest_examined=smallest,
        study_status="Unmeasured workload. This report prices candidate encodings only.",
        teacher_positions=0,
        note="Run a behavioral and latency study on this checkpoint before choosing a generation.",
    )


def protected_output(file, source):
    return any(
        file.resolve().is_relative_to(directory.resolve())
        for directory in (
            source,
            Path(os.getenv("ANPM_CHECKPOINT_DIR", str(Path.home() / ".local/state/anpm/pathways"))),
        )
    )


def write_report(file, source, report):
    if file is None:
        print(json.dumps(report, indent=2))
        return
    if protected_output(file, source):
        raise ValueError("Report output must be outside the source directory")
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=file.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(report, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, file)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=Path.home() / ".local/state/anpm/pathways")
    parser.add_argument("--output", type=Path, help="Write outside the store. Default is stdout.")
    args = parser.parse_args()
    if args.output is not None and protected_output(args.output, args.store):
        parser.error("Report output must be outside the source directory")
    with guarded_training() as guard:
        result = scan(args.store, guard.check)
        guard.check()
        write_report(args.output, args.store, result)


if __name__ == "__main__":
    main()
