"""Measure three first encounters, abrupt process exit, restart and two matched inference arms."""
import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

from inkling import save_report
from moc_admission import RamAdmissions
from moc_client import ask_moc
from moc_teacher_graph import execute

ROOT = Path(__file__).resolve().parents[1]
PCT = runpy.run_path(str(ROOT / "scripts/bench-percentage.py"))
BIND = runpy.run_path(str(ROOT / "scripts/bench-percentage-binding.py"))
CLOCK = PCT["CLOCK"]


def condensed(sample):
    trace = sample["trace"]
    return {k: v for k, v in trace.items() if k in ("id", "route", "answer", "prompt_rows", "decode_rows",
            "bindings", "admission", "compiled_graph", "stages", "accepted", "reason", "finish_reason")} | {
                "elapsed_ms": sample["ms"], "positions": sample["positions"]}


def teach(location):
    store = RamAdmissions(location / "checkpoint")
    out = {"initial": store.measure(), "primers": []}
    for op, prompt in PCT["PRIMERS"]:
        s = PCT["measured"](ask_moc, prompt, desktop_clock=CLOCK, save=False, admissions_path=store)
        trace = s["trace"]
        PCT["COMMON"]["verify_native"](trace)
        if trace["route"] != "inkling" or trace["admission"]["decision"] != "admitted":
            raise RuntimeError(f"Primer {op}: {trace['admission']}")
        out["primers"].append({"operation": op, "prompt": prompt, "sample": condensed(s), "memory": store.measure()})
        print("Teacher admitted", op, flush=True)
    out["rows"] = store.records()
    save_report(location / "teacher.json", out)
    # The parent checks recovery after this exit. Never call store.flush() or shutdown hooks.
    os._exit(0)


def grade_text(text, expected):
    if expected is None:
        return None
    match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s+([A-Za-z]+)\b", text or "")
    from moc_percentage import UNITS
    return bool(match and Fraction(match[1]) == BIND["target"](expected)
                and UNITS.get(match[2].casefold()) == expected["unit"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Fresh experiment directory")
    parser.add_argument("--teach-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.teach_worker:
        teach(args.output)
        return
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    output = dest / "runtime.json"
    with output.open("x") as f:
        f.write('{"status":"starting"}\n')
    report = {"status": "running", "started_utc": datetime.now(timezone.utc).isoformat(), "clock": CLOCK,
              "environment": PCT["COMMON"]["environment"](), "cases": [], "schema": "anpm.ram-pathway-trial.v1"}
    files = ("scripts/moc_teacher_graph.py", "scripts/moc_percentage.py", "scripts/moc_admission.py",
             "scripts/moc_ram.py", "scripts/moc_client.py", "scripts/bench-ram-pathways.py")
    report["source_sha256"] = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in files}
    report["fixtures_sha256"] = {"known": BIND["KNOWN_SHA"], "fresh": BIND["FRESH_SHA"]}
    with tempfile.TemporaryDirectory(prefix="anpm-power-cycle-") as tmp:
        teaching = Path(tmp)
        subprocess.run([sys.executable, __file__, "--teach-worker", "--output", tmp], check=True)
        acquired = json.loads((teaching / "teacher.json").read_bytes())
        store = RamAdmissions(teaching / "checkpoint")
        rows = store.records()
        if not rows or rows != acquired.pop("rows"):
            raise RuntimeError("Recovered rows differ from the acknowledged rows")
        recovered = store.measure()
        after = acquired["primers"][-1]["memory"]
        report.update(**acquired, recovered=recovered, rows_recovered=len(rows))
        save_report(dest / "learned-graph.json", {"schema": "anpm.admission-snapshot.v1", "rows": rows,
                    "source": "Inkling teaching child, recovered by parent", "memory": after})
        save_report(output, report)
        for label, fixture, sha in (("known", BIND["KNOWN"], BIND["KNOWN_SHA"]),
                                    ("fresh", BIND["FRESH"], BIND["FRESH_SHA"])):
            for case in BIND["load_panel"](fixture, sha, label):
                expected = case["expected"]
                # Same frozen three-record starting set for all cases. An unexpected admission is a protocol failure.
                direct = PCT["direct"](case["prompt"])
                hybrid = PCT["measured"](ask_moc, case["prompt"], desktop_clock=CLOCK, save=False, admissions_path=store)
                native = PCT["native_checks"](direct, hybrid)
                trace = hybrid["trace"]
                hit = trace["route"] == "moc"
                numeric = grade_text(trace["answer"], expected)
                ok = (hit and trace["bindings"] == expected and numeric
                      and execute(trace["compiled_graph"], expected)[1] == BIND["target"](expected)) if expected else not hit
                report["cases"].append({**case, "direct": condensed(direct), "hybrid": condensed(hybrid),
                    "expected_value": str(BIND["target"](expected)) if expected else None,
                    "route_check": bool(ok), "hybrid_surface_grade": numeric,
                    "direct_surface_grade": grade_text(direct["trace"]["answer"], expected), "native_checks": native})
                if store.records() != rows:
                    raise RuntimeError("Evaluation changed the learned graph")
                save_report(output, report)
                print(label, case["id"], trace["route"], bool(ok), flush=True)
    report.update(status="complete", finished_utc=datetime.now(timezone.utc).isoformat())
    save_report(output, report)


if __name__ == "__main__":
    main()
