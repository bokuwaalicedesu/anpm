"""Run the matched scope lessons once, with durable per-question Inkling observations."""
import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path

from moc_curriculum import write_durable
from moc_curriculum_teacher import teacher
from moc_offer_scope import TEACH_POLICY
from moc_ram_guard import require_headroom
from moc_training_supervisor import training_cli
from path_native_client import DEFAULT_URL

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"benchmarks/offer-scope"
STUDY = ROOT/"docs/experiments/2026-12-07-offer-scope"
TRAIN = "82b2728472e6cea05365addf0f83b42dcf8fe13260258edd19ccf0bba9ce14a5"
HOLDOUT = "4c8e5ee8af7b60c3f3d4a55707a49527d9e8145ca497d7b72dc95870824dd6b5"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def collect(folder, endpoint):
    train, holdout = DATA/"train-v1.json", DATA/"holdout-v1.json"
    if digest(train)!=TRAIN or digest(holdout)!=HOLDOUT:
        raise ValueError("Frozen study inputs changed")
    native = run_path(str(ROOT/"scripts/train-public-binding.py"))["native_identity"](endpoint)
    native["max_tokens"] = 2048
    identity=dict(native=native,train_sha256=TRAIN,holdout_sha256=HOLDOUT,
                  policy_sha256=sha256(TEACH_POLICY.encode()).hexdigest(), protocol_sha256=digest(DATA/"protocol-v1.md"))
    identity_file=folder/"identity.json"
    if identity_file.exists() and json.loads(identity_file.read_bytes())!=identity:
        raise ValueError("Study identity differs from the existing observation ledger")
    write_durable(identity_file,identity)
    for row in json.loads(train.read_bytes())["examples"]:
        prompt = row["prompt"]
        target = folder/"observations"/(row["id"]+".json")
        if target.exists():
            old=json.loads(target.read_bytes())
            if old["identity"]!=identity or old["prompt"]!=prompt or old["case_id"]!=row["id"]:
                raise ValueError("Saved observation mismatches the frozen request")
            continue
        require_headroom()
        raw = teacher({"prompt":prompt},endpoint,policy=TEACH_POLICY)
        raw.update(case_id=row["id"], family=row["family"], prompt=prompt, identity=identity)
        write_durable(target,raw)
        print(row["id"],raw["finish_reason"],raw["positions"],flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study",type=Path,default=STUDY)
    parser.add_argument("--url",default=DEFAULT_URL)
    args=parser.parse_args()
    args.study.mkdir(exist_ok=True,parents=True)
    fd=os.open(args.study,os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        collect(args.study,args.url)
    finally:
        os.close(fd)
    return 0


if __name__=="__main__":
    raise SystemExit(training_cli(main,__file__))
