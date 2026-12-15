"""Acquire and qualify source-grounded binding evidence from the local Inkling checkpoint."""
import argparse
from collections import defaultdict
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
from runpy import run_path
from urllib.request import urlopen

import moc_public_binding as learning
from moc_curriculum import write_durable
from moc_ram_guard import require_headroom
from moc_training_supervisor import training_cli
from path_native_client import DEFAULT_URL, ask


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "benchmarks/public-binding"
DEFAULT_STUDY = ROOT / "docs/experiments/2026-12-07-automatic-public-binding"
HOLDOUT_SHA = "b43178081d1da71f20f27df2799ddad378005b76891cbe4becbfdefa9c9bff64"
TEACHER_SHA = "b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699"
CEILING, RESERVE = 16384, 2048


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def data(path):
    return json.loads(path.read_bytes())


def native_identity(endpoint):
    with urlopen(endpoint.rstrip("/") + "/props", timeout=10) as resp:
        props = json.load(resp)
    get_digest = run_path(str(ROOT / "scripts/bench-continual-composition.py"))["model_digest"]
    model = Path(props["model_path"])
    model_hash, _ = get_digest(model)
    if (model_hash != TEACHER_SHA or props["default_generation_settings"]["n_ctx"] != RESERVE
            or props["anpm_runtime"] != "inkling-observer-v1"):
        raise ValueError("Unexpected teacher checkpoint, runtime or context.")
    return dict(model=model.name, model_sha256=model_hash, engine=props["build_info"],
                runtime=props["anpm_runtime"], context=RESERVE, max_tokens=1536, temperature=0, seed=42,
                cache_prompt=False, kernel=platform.release(), python=platform.python_version(),
                template_sha256=sha256(props["chat_template"].encode()).hexdigest())


class Observations:
    def __init__(self, study, identity, endpoint):
        self.folder = study / "observations"
        self.folder.mkdir(exist_ok=True)
        self.identity = identity
        self.endpoint = endpoint
        self.spend = defaultdict(int)
        for path in self.folder.glob("*.json"):
            row = data(path)
            if row["identity"] != identity:
                raise ValueError(f"Observation from a different study: {path}")
            self.spend[row["source"]] += row["positions"]

    def get(self, example, kind, prompt, policy):
        item, source = example["id"], example["source"]
        if not re.fullmatch(r"[\w.-]+", item) or not re.fullmatch(r"[\w.-]+", kind):
            raise ValueError("Invalid record ID")
        target = self.folder / f"{item}.{kind}.json"
        if target.exists():
            old = data(target)
            if (old["prompt"], old["policy"], old["source"], old["kind"]) != (prompt, policy, source, kind):
                raise ValueError("A saved request differs from the current training protocol")
            return old
        if self.spend[source] + RESERVE > CEILING:
            return None
        require_headroom()
        run = ask(prompt, namespace="automatic-public-binding-v1", mode="control", base_url=self.endpoint,
                  messages=[{"role":"system", "content":policy},{"role":"user", "content":prompt}],
                  chat_kwargs={"anpm_clock_supplied":True}, max_tokens=1536, save=False, pieces=False)
        row = {k: run[k] for k in ("id","created_at","answer","finish_reason","route","elapsed_ms",
                                    "prompt_rows","decode_rows","engine_timings","rendered_prompt")}
        row.update(identity=self.identity, item=item, source=source, kind=kind, prompt=prompt, policy=policy,
                   positions=run["prompt_rows"] + run["decode_rows"], prompt_ids=run["native"]["prompt_ids"],
                   output_ids=[token["token_id"] for token in run["tokens"]])
        write_durable(target, row)
        if row["route"] != "inkling" or row["engine_timings"]["cache_n"] != 0 or row["positions"] > RESERVE:
            raise RuntimeError("Native control or predeclared position reservation failed.")
        self.spend[source] += row["positions"]
        print(f"{item} {kind}: {row['positions']} Inkling positions ({row['finish_reason']})",flush=True)
        return row


def qualify(example, original, observations):
    if original is None:
        return dict(status="budget", reason="Insufficient position reserve for original")
    try:
        proposed = learning.proposal(example["prompt"], example["expected_scalar"], original)
        checks = learning.challenges(example["prompt"], proposed)
    except (ValueError, ArithmeticError) as exc:
        return dict(status="rejected", reason=str(exc), step="original")
    runs = [observations.get(example, "check-" + str(i + 1), q["prompt"], learning.CHECK_POLICY)
            for i, q in enumerate(checks)]
    if None in runs:
        return dict(status="budget", reason="Insufficient reserve for both independent checks")
    try:
        result = learning.qualify(example["prompt"], proposed, checks, runs)
    except (ValueError, ArithmeticError) as exc:
        return dict(status="rejected", reason=str(exc), step="counterfactuals", checked_evidence=getattr(exc,"checks",[]))
    return dict(status="qualified", qualified=result)


def acquire(args):
    if digest(DATA / "holdout-v1.json") != HOLDOUT_SHA:
        raise ValueError("Independent evaluation seal changed")
    manifest = DATA / "train-v1.json"
    fixture = data(manifest)
    rows = fixture["examples"]
    selected = []
    counts = defaultdict(int)
    for row in rows:
        if counts[row["source"]] < 4:
            selected.append(row)
            counts[row["source"]] += 1
    if set(counts) != {"gsm8k", "aqua"} or len({row["id"] for row in selected}) != len(selected):
        raise ValueError("Unexpected source identities or duplicate IDs")
    identity = dict(native=native_identity(args.url), source_sha256=digest(manifest), holdout_sha256=HOLDOUT_SHA,
                    protocol_sha256=digest(DATA / "protocol-v1.md"))
    observations = Observations(args.study, identity, args.url)
    write_durable(args.study / "identity.json", identity)
    originals = {r["id"]: observations.get(r, "original", r["prompt"], learning.PROPOSAL_POLICY) for r in selected}
    if args.originals_only:
        return
    results = []
    for row in selected:
        record = qualify(row, originals[row["id"]], observations)
        record.update(id=row["id"],source=row["source"])
        results.append(record)
        write_durable(args.study / "qualification.json", dict(identity=identity, results=results,
                      positions=dict(observations.spend), complete=len(results)==len(selected)))
        print(row["id"],record["status"],record.get("reason",""),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=DEFAULT_STUDY)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--originals-only", action="store_true")
    args = parser.parse_args()
    args.study.mkdir(parents=True, exist_ok=True)
    fd = os.open(args.study, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        acquire(args)
    finally:
        os.close(fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(training_cli(main, __file__))
