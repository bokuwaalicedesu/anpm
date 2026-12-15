"""Locate durable desktop stores and recover pathways from the original session layout."""
from datetime import datetime, timezone
import re

from moc_ram import Packed


RUN_NAME = re.compile(r"\d{8}T\d{6}Z-[a-z0-9_]+")


def run_directories(parent):
    if not parent.is_dir():
        return
    for path in sorted(parent.iterdir()):
        if not RUN_NAME.fullmatch(path.name) or not path.is_dir() or path.is_symlink():
            continue
        try:
            instant = datetime.strptime(path.name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        yield path, instant


def recover_previous_sessions(store):
    """Carry accepted checkpoints forward; isolated benchmarks use a different directory."""
    parent = store.path.with_name(store.path.name + "-sessions")
    for source, _ in run_directories(parent):
        for checkpoint in sorted(source.glob("*.apm")):
            try:
                key = bytes.fromhex(checkpoint.stem)
                if len(key) != 32 or checkpoint.is_symlink():
                    raise ValueError("Invalid source checkpoint")
                row = Packed.read(checkpoint, key).public()
                store.admit(row["contract"], row["program"], row["provenance"], graph=row.get("graph"))
            except (ValueError, OSError) as exc:
                # The first valid computation for a contract stays authoritative.
                # Keep a bad or conflicting original available for inspection.
                store.checkpoint_errors[str(checkpoint.relative_to(parent.parent))] = str(exc)
