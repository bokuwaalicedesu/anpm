"""Run with the WSL development Python and the native Inkling control server online."""
import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import tempfile
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_ram import RamAdmissions


PROMPT = "what day is tomorrow ?"
BOUNDARY = "2026-12-31T15:30:00+00:00"
FIELDS = ("id", "prompt", "answer", "instant", "default_zone", "bindings", "admission", "route",
          "reason", "program", "candidate_program", "elapsed_ms", "ordinary_wall_ms",
          "prompt_rows", "decode_rows", "foreground_teacher_calls")


def exercise(store, prompt, reference=None, *, learn=False):
    trace = ask_moc(prompt, desktop_clock=reference, admissions_path=store, grounded=True, save=False)
    row = {k: trace[k] for k in FIELDS if k in trace}
    row["lookup"] = [s["details"] for s in trace["stages"] if s["name"] == "normalize"]
    row["execution"] = [s["details"] for s in trace["stages"] if s["name"] in ("local_date", "shift_days", "weekday_iso")]
    bound = trace["bindings"]
    instant = datetime.fromisoformat(trace["instant"])
    local_tomorrow = instant.astimezone(ZoneInfo(bound["zone"])).date() + timedelta(days=1)
    row["check_expected"] = local_tomorrow.strftime("%A, %Y-%m-%d")
    if learn:
        route_ok = (trace["route"] == "inkling" and trace["admission"]["decision"] == "admitted"
                    and len(trace["foreground_teacher_calls"]) == 1 and trace["prompt_rows"] > 0)
    else:
        route_ok = (trace["route"] == "moc" and trace["admission"]["decision"] == "hit"
                    and not trace["foreground_teacher_calls"] and trace["prompt_rows"] == trace["decode_rows"] == 0)
    row["passed"] = (bound["reference"] == "tomorrow" and bound["offset_days"] == 1
                     and row["answer"] == row["check_expected"] and route_ok)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check-personal", action="store_true",
                        help="Also run the exact question on the user's configured persistent store")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="anpm-relative-") as tmp:
        memory = RamAdmissions(tmp)
        result = {"initial_records": len(list(Path(tmp).glob("*.apm"))), "cases": {}}
        cases = result["cases"]
        cases["cold"] = exercise(memory, PROMPT, learn=True)
        cases["warm"] = exercise(memory, PROMPT)
        # Construct a new RAM index from durable checkpoints; request-defined zones
        # must both resolve against their own local day at the same physical instant.
        restored = RamAdmissions(tmp)
        for name, query in (("tokyo", "What day will it be tomorrow in Tokyo?"),
                            ("los_angeles", "What's tomorrow's date in Los Angeles?")):
            cases[name] = exercise(restored, query, BOUNDARY)
        cases["leap_day"] = exercise(restored, "What day is tomorrow in UTC?", "2028-02-28T23:59:00+00:00")
        result["final_records"] = len(list(Path(tmp).glob("*.apm")))
    if args.check_personal:
        cases["personal"] = exercise(ram_admission_store(), PROMPT)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    for name, row in cases.items():
        print(name, row["passed"], row["route"], row["admission"]["decision"], row["answer"], row["elapsed_ms"])
    if not all(row["passed"] for row in cases.values()) or (result["initial_records"], result["final_records"]) != (0, 1):
        raise SystemExit("Validation failed; inspect the saved traces.")


if __name__ == "__main__":
    main()
