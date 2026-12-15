"""Copy the serving source and record digests used by both offline candidate arms."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    if args.receipt.exists() or args.destination.exists():
        raise FileExistsError("Choose a new snapshot path and receipt.")
    args.destination.mkdir(parents=True)
    serving = args.destination / "scripts"
    shutil.copytree(PROJECT / "scripts", serving, ignore=shutil.ignore_patterns("__pycache__"))
    for folder in ("benchmarks", "native", "research", "docs", "include", "src"):
        location = PROJECT / folder
        if location.exists():
            (args.destination / folder).symlink_to(location, target_is_directory=True)
    files = {p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(serving.glob("*.py"))}
    args.receipt.write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),
        source=str(PROJECT/"scripts"), snapshot=str(serving), files=files),indent=2)+"\n")
