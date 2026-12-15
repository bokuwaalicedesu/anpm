"""Collect independent, matched scope lessons; resume from fsynced local Inkling responses."""

import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

from moc_curriculum import write_durable
from moc_curriculum_teacher import teacher
from moc_ram_guard import require_headroom
from moc_training_supervisor import training_cli
from path_native_client import DEFAULT_URL

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "benchmarks/context-composition/retail-train-v1.json"
STUDY = ROOT / "docs/experiments/2026-12-07-context-composition/retail"
POLICY = """Read the shopping question. Give only a JSON object with these five fields:
target: copy the noun of the item whose price the shopper requests.
scope: "all" for a general storewide offer, or "named" if available on specified items.
exception: copy the noun of the explicitly excluded item, or "none" if there is no exclusion.
applies: "yes" if this discount applies to the target, "no" if it does not, "unknown" if undetermined.
price: the final numeric amount paid for that target. Give the original amount when ineligible.
Use lowercase strings for target, scope, exception and applies. Do not add other fields."""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--study", type=Path, default=STUDY)
    args = parser.parse_args()
    observations = args.study / "observations"
    observations.mkdir(exist_ok=True, parents=True)
    with (args.study / "acquisition.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        native = run_path(str(ROOT / "scripts/train-public-binding.py"))["native_identity"](args.url)
        native["max_tokens"] = 2048
        identity = dict(
            native=native,
            train_sha256=sha256(TRAIN.read_bytes()).hexdigest(),
            policy_sha256=sha256(POLICY.encode()).hexdigest(),
        )
        path = args.study / "identity.json"
        if path.exists() and json.loads(path.read_bytes()) != identity:
            raise ValueError("Teacher, policy or frozen lessons changed")
        write_durable(path, identity)
        for row in json.loads(TRAIN.read_bytes())["examples"]:
            require_headroom()
            dest = observations / (row["id"] + ".json")
            if dest.exists():
                saved = json.loads(dest.read_bytes())
                if (saved["identity"], saved["case_id"], saved["prompt"]) != (
                    identity,
                    row["id"],
                    row["prompt"],
                ):
                    raise ValueError("Existing observation does not match frozen lesson")
                continue
            raw = teacher({"prompt": row["prompt"]}, args.url, policy=POLICY)
            raw.update(case_id=row["id"], family=row["family"], prompt=row["prompt"], identity=identity)
            write_durable(dest, raw)
            print(row["id"], raw["positions"], raw["finish_reason"], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(training_cli(main, __file__))
