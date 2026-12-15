"""Acquire a small, version-pinned donor prompt set using the local Inkling teacher."""
import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path
from urllib.request import urlopen

from moc_curriculum import write_durable
from moc_ram_guard import require_headroom
from moc_training_supervisor import training_cli
from path_native_client import DEFAULT_URL, ask


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "benchmarks/external-curriculum/smoltalk-pilot-v1.json"
MANIFEST_SHA = "7d5d2830aaa7d713f43d73772ca8a023b313075ea03fff35ea487dcd9da56952"
TEACHER_SHA = "b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699"
REPORT = ROOT / "docs/experiments/2026-12-07-public-curriculum"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPORT / "observations")
    parser.add_argument("--url", default=DEFAULT_URL)
    opts = parser.parse_args()
    manifest_bytes = MANIFEST.read_bytes()
    if sha256(manifest_bytes).hexdigest() != MANIFEST_SHA:
        raise ValueError("The reviewed pilot manifest has changed.")
    manifest = json.loads(manifest_bytes)
    opts.output.mkdir(parents=True, exist_ok=True)
    with urlopen(opts.url.rstrip("/") + "/props", timeout=10) as resp:
        props = json.load(resp)
    model = Path(props["model_path"])
    model_digest = run_path(str(ROOT / "scripts/bench-continual-composition.py"))["model_digest"]
    digest, _ = model_digest(model)
    if digest != TEACHER_SHA:
        raise ValueError("This pilot requires the recorded Inkling checkpoint.")
    policy = {"model_sha256": digest, "model_file": model.name, "build": props["build_info"],
              "manifest_sha256": MANIFEST_SHA, "seed": 42, "temperature": 0, "max_tokens": 2048,
              "cache_prompt": False, "mode": "control", "tools": [], "chat_template_kwargs": {"anpm_clock_supplied": True},
              "template_sha256": sha256(props["chat_template"].encode()).hexdigest()}
    descriptor = os.open(opts.output, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        observe(manifest["examples"], opts.output, opts.url, policy)
    finally:
        os.close(descriptor)
    return 0


def observe(examples, output, url, policy):
    for example in examples:
        require_headroom()
        target = output / (example["id"] + ".json")
        if target.exists():
            saved = json.loads(target.read_bytes())
            if (saved["policy"] != policy or saved["prompt"] != example["prompt"] or
                    saved["source_id"] != example["id"] or saved["route"] != "inkling"):
                raise ValueError(f"Existing observation has a different identity: {target}")
            continue
        run = ask(example["prompt"], messages=example["messages"], base_url=url,
                  namespace="public-curriculum-smoltalk-v1", mode="control", save=False, pieces=False,
                  max_tokens=policy["max_tokens"], chat_kwargs=policy["chat_template_kwargs"])
        run["output_ids"] = [t["token_id"] for t in run.pop("tokens")]
        run.update(schema="anpm.public-teacher-observation.v1", source_id=example["id"], policy=policy)
        write_durable(target, run)
        print(f"{example['id']} {run['finish_reason']} {run['prompt_rows']}+{run['decode_rows']} rows", flush=True)


if __name__ == "__main__":
    raise SystemExit(training_cli(main, __file__))
