"""Admit selected completed native answers from the desktop history without another teacher call."""
import argparse
import fcntl
import json
from pathlib import Path

from moc_admission import ram_admission_store
from moc_client import history_file
from moc_explanation_inference import admit_observation


def load_observations(history, request_ids):
    selected = {}
    with Path(history).open() as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            key = row.get("id")
            if key not in request_ids:
                continue
            native = row.get("native") or {}
            if (key in selected or row.get("route") != "inkling" or native.get("mode") != "control"
                    or native.get("prompt") != row.get("prompt") or native.get("answer") != row.get("answer")):
                raise ValueError("Ambiguous or mismatched ordinary teacher record: " + key)
            selected[key] = (row["prompt"], native)
    missing = set(request_ids) - set(selected)
    if missing:
        raise ValueError("Unknown desktop request IDs: " + ", ".join(sorted(missing)))
    return selected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, default=history_file())
    parser.add_argument("--request-id", action="append", required=True, help="Foreground ID from the saved desktop trace")
    parser.add_argument("--store", type=Path, required=True, help="Destination RAM checkpoint directory")
    args = parser.parse_args()
    entries = load_observations(args.history, args.request_id)
    store = ram_admission_store(args.store)
    for key in dict.fromkeys(args.request_id):
        receipt = admit_observation(store, *entries[key])
        print(json.dumps({"desktop_request_id": key, "teacher_positions_used_by_backfill": 0, **receipt}))
