"""Qualify explicitly selected native receipts. The source history and teacher answers stay intact."""
import argparse
import json
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from moc_admission import ram_admission_store
from moc_client import ask_moc, history_file, native_control
from moc_count_lesson import admit_observation
from moc_ram import RamAdmissions

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--request-id", action="append", required=True)
    args = parser.parse_args()
    entries = runpy.run_path(str(SCRIPTS / "backfill-explanation.py"))["load_observations"](history_file(), args.request_id)
    store = ram_admission_store(args.store)
    receipts = []
    for key in args.request_id:
        prompt, native = entries[key]
        result = admit_observation(store, prompt, native, lambda q:native_control(q, None, general_text=True, max_tokens=1024))
        receipts.append({"desktop_request_id": key, "prompt": prompt, **result})
    again = []
    with patch("moc_client.native_control", side_effect=AssertionError("Unexpected teacher call")):
        for prompt in dict.fromkeys([p for p, _ in entries.values()] + ["I started with 54 apples, then I eat 8. How many apples are left?", "31 pears minus 8 pears"]):
            r = ask_moc(prompt, admissions_path=RamAdmissions(args.store), grounded=True, save=False)
            again.append({k:r.get(k) for k in ("prompt","answer","route","program","elapsed_ms","prompt_rows","decode_rows")})
    print(json.dumps({"admissions": receipts, "reopened_personal_store": again}, indent=2))
