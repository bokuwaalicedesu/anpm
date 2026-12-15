"""Teach independent concepts through their ordinary public entry point; retain each receipt."""
import argparse
import hashlib
import json
from pathlib import Path
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_ram_guard import require_headroom
from moc_router_cycle import _save

base = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("store", type=Path)
parser.add_argument("out", type=Path)
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
raw = (base / "foundations.json").read_bytes()
assert hashlib.sha256(raw).hexdigest() == (base / "foundations.sha256").read_text().split()[0]
plan = json.loads(raw)
store = ram_admission_store(args.store)
for case in ("case_1","case_2"):
    for i, (label,prompt) in enumerate(plan[case]):
        output = args.out / f"{case}-{i+1}.json"
        if output.exists():
            previous = json.loads(output.read_bytes())
            if previous["prompt"] == prompt and (previous.get("concept_explanation") or {}).get("claim_id"):
                continue
        require_headroom()
        run = ask_moc(prompt, admissions_path=store, save=False, grounded=True, general_max_tokens=1400)
        _save(output,run)
        print(label,run.get("route"),run.get("admission",{}).get("decision"),round(run["elapsed_ms"],1),flush=True)
