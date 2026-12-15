"""Record first encounters and cross-context reuse with a new, isolated calendar store."""
import argparse
import datetime as dt
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from moc_client import ask_moc


def utcnow():
    return dt.datetime.now(dt.timezone.utc).isoformat()


# Each call executes in a fresh Python process. The user-facing store is never selected.
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()
    folder = args.output_dir.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    store = folder / "admissions.sqlite3"
    cases = [
        ("today-first", "what day is today", "2026-12-31T15:30:00+00:00", "Friday, 2027-01-01"),
        ("today-paraphrase", "What day of the week is it today in Los Angeles?", "2028-02-29T03:00:00+00:00", "Monday, 2028-02-28"),
        ("tomorrow-first", "Give me tomorrow’s weekday and ISO date in Tokyo.", "2026-12-31T15:30:00+00:00", "Saturday, 2027-01-02"),
        ("tomorrow-second", "Give me tomorrow’s weekday and ISO date in Los Angeles.", "2026-12-31T15:30:00+00:00", "Friday, 2027-01-01"),
    ]
    summary = {"started_utc": utcnow(), "initial_store_bytes": 0, "native_cap": 256,
               "method": "Fresh admissions file, warm model, each call in a separate application process. Same instant for the tomorrow city pair. Each expected string is recorded independently of the response. One sample per condition.", "cases": []}
    for name, prompt, instant, expected in cases:
        receipt = folder / (name + ".json")
        subprocess.run([sys.executable, __file__, "--one", str(store), str(receipt), prompt, instant], check=True)
        run = json.loads(receipt.read_text())
        summary["cases"].append({"name":name, "prompt":prompt, "instant":instant, "expected":expected,
                                 "answer":run["answer"], "correct":run["answer"] == expected,
                                 "route":run["route"], "decision":run["admission"]["decision"],
                                 "rows":[run["prompt_rows"], run["decode_rows"]], "elapsed_ms":run["elapsed_ms"],
                                 "finish_reason":(run.get("native") or {}).get("finish_reason"),
                                 "teacher_id":run["admission"].get("teacher_request_id"), "trace":receipt.name})
        print(json.dumps(summary["cases"][-1], ensure_ascii=False), flush=True)
    with sqlite3.connect(store) as db:
        summary["admitted_procedures"] = db.execute("select count(*) from procedures").fetchone()[0]
    summary["store_bytes"] = store.stat().st_size
    summary["completed_utc"] = utcnow()
    (folder / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--one":
        _, _, store, receipt, prompt, instant = sys.argv
        result = ask_moc(prompt, instant=instant, save=False, admissions_path=store)
        Path(receipt).write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    else:
        main()
