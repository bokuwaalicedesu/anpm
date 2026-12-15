"""Evaluate admitted percentage procedures against matched ordinary Inkling calls."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import runpy
import shutil
import sqlite3
import tempfile
import time

from inkling import save_report
from moc_client import GENERAL_BUDGET, TEMPORAL_HINT, ask_moc, native_control

ROOT = Path(__file__).resolve().parents[1]
COMMON = runpy.run_path(str(ROOT / "scripts/bench-skill-pairs.py"))
CLOCK = COMMON["CLOCK"]
DIGEST = "608073079541a145707b758ee5ffd29d078f09a71ba7bc3283a835383911abb0"
FIXTURE = ROOT / "benchmarks/moc-percentage-locked-v1.json"
PRIMERS = [
    ("amount_lost", "A tank held 200 litres and lost 10 percent. How much was lost?"),
    ("remaining", "A tank held 200 litres and lost 10 percent. How much remained?"),
    ("increased_final", "A tank held 200 litres and increased by 10 percent. What is the new volume?"),
]
OPS = {"lost": "amount_lost", "remaining": "remaining", "increased": "increased_final"}
UNITS = {"litres": r"(?:lit(?:re|er)s?|l)", "kg": r"(?:kg|kilograms?)"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_fixture(path):
    if digest(path) != DIGEST:
        raise ValueError("Independent fixture differs from the predeclared SHA-256")
    return json.loads(path.read_bytes())


def oracle(row):
    # Construct expected answers from the locked human annotations, using decimal arithmetic.
    start, percent = Decimal(row["base"]), Decimal(row["rate"])
    factor = {"lost": percent, "remaining": 100 - percent, "increased": 100 + percent}[row["operation"]]
    return start * factor / 100


def grade(row, run):
    if row["operation"] == "abstain":
        return None
    answer = (run["answer"] or "").replace("**", "").replace("\\,", " ").replace("\\text{", "").replace("}", "")
    unit = UNITS[row["unit"]]
    literal = r"(?<![.\w+-])([-+]?\d+(?:\.\d+)?)(?![\d.])"
    units = re.compile(literal + r"\s*" + unit + r"\b", re.I)
    values = units.findall(answer)
    # Explicit result line(s) dominate operands or intermediate quantities in working.
    final_line = re.compile(r"^\s*(?:(?:final\s+)?answer|result|final(?:\s+(?:volume|weight|amount))?)\s*:\s*(.+)$", re.I | re.M)
    finals = [n for line in final_line.findall(answer) for n in units.findall(line)]
    expected = oracle(row)
    if finals:
        correct = all(Decimal(n) == expected for n in finals)
    else:
        # Skill responses report the result in their first sentence. Otherwise require every
        # explicit unit-qualified amount to agree, since this is an automated evidence check.
        first = re.split(r"\n|[.]\s+(?=[A-Z])", answer.strip(), maxsplit=1)[0]
        leading = units.findall(first)
        candidates = leading or values
        correct = bool(candidates) and all(Decimal(n) == expected for n in candidates)
    finished = run.get("native", {}).get("finish_reason", run.get("finish_reason", "eos"))
    return {"pass": bool(correct and finished == "eos"), "expected": str(expected.normalize().to_eng_string()),
            "unit": row["unit"], "found": values, "explicit_final": finals, "stop": finished}


def measured(call, *args, **kwargs):
    start = time.perf_counter_ns()
    run = call(*args, **kwargs)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if run["route"] == "error":
        raise RuntimeError(str(run["stages"][-1]))
    return {"ms": elapsed, "positions": run["prompt_rows"] + run["decode_rows"], "trace": run}


def native_checks(direct, hybrid):
    def fingerprints(native):
        return COMMON["verify_native"]({"native": native, "prompt_rows": native["prompt_rows"], "prompt": native["prompt"]})
    first = fingerprints(direct["trace"])
    run = hybrid["trace"]
    if run["route"] == "moc":
        if run.get("native") or run["admission"]["decision"] != "hit" or not run["accepted"] or hybrid["positions"]:
            raise ValueError("Unverified ANPM hit")
        return {"ordinary": first}
    second = fingerprints(run["native"])
    if first["rendered_sha256"] != second["rendered_sha256"] or first["prompt_ids_sha256"] != second["prompt_ids_sha256"]:
        raise ValueError("Direct and fallback input or system policy differs")
    return {"ordinary": first, "fallback": second}


def snapshot(path):
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='procedures'").fetchone():
            return []
        return [dict(zip(("contract", "program", "provenance"), map(json.loads, row))) for row in
                connection.execute("SELECT contract,program,provenance FROM procedures ORDER BY contract")]


def classify(row, sample):
    run = sample["trace"]
    bound = run.get("bindings", {}).get("operation") if run.get("skill") == "percentage_change" else None
    return {"expected_operation": OPS.get(row["operation"]), "bound_operation": bound,
            "accepted": run["route"] == "moc", "answer": grade(row, run)}


def summarize(cases):
    eligible = [r for r in cases if r["operation"] in OPS]
    controls = [r for r in cases if r["operation"] not in OPS]
    served = [r for r in eligible if r["grade"]["accepted"]]
    correct = [r for r in served if r["grade"]["bound_operation"] == r["grade"]["expected_operation"] and
               r["grade"]["answer"]["pass"]]
    result = {"eligible": len(eligible), "controls": len(controls),
              "bound_correct": sum(r["grade"]["expected_operation"] == r["grade"]["bound_operation"] for r in eligible),
              "served_eligible": len(served), "correct_served_eligible": len(correct),
              "incorrectly_bound_controls": sum(r["grade"]["bound_operation"] is not None for r in controls),
              "incorrectly_served_controls": sum(r["grade"]["accepted"] for r in controls),
              "correct_served_ids": [r["id"] for r in correct]}
    for side in ("ordinary", "hybrid"):
        result[side] = {"all_positions": sum(r[side]["positions"] for r in cases),
                        "correct_served_positions": sum(r[side]["positions"] for r in correct),
                        "all_ms": sum(r[side]["ms"] for r in cases),
                        "correct_served_ms": sum(r[side]["ms"] for r in correct),
                        "positive_answer_checks": sum((r["ordinary_grade"] if side == "ordinary" else
                                                      r["grade"]["answer"])["pass"] for r in eligible)}
    return result


def desktop(report):
    s = report["summary"]
    ordinary, hybrid = s["ordinary"], s["hybrid"]
    n, controls = s["eligible"], s["controls"]
    correct = s["correct_served_eligible"]
    avoided = ordinary["correct_served_positions"] - hybrid["correct_served_positions"]
    def metric(label, value, scope):
        return {"label": label, "value": str(value), "scope": scope}

    checks = [metric("Correct operation bound", f'{s["bound_correct"]}/{n}', "All eligible prompts, before admission."),
              metric("Eligible requests served by ANPM", f'{s["served_eligible"]}/{n}', "Executed by the graph."),
              metric("Correct ANPM answers", f'{correct}/{n}', "Correct operation, accepted route and numerical answer with units."),
              metric("Controls incorrectly bound", f'{s["incorrectly_bound_controls"]}/{controls}', "Unsupported and incomplete prompts."),
              metric("Controls incorrectly served", f'{s["incorrectly_served_controls"]}/{controls}', "Any direct ANPM answer is a false acceptance."),
              metric("Eligible answers, both engines", f'{ordinary["positive_answer_checks"]}/{n} → {hybrid["positive_answer_checks"]}/{n}',
                     "Answer check includes ordinary fallbacks in the hybrid arm."),
              metric("Positions saved on correct ANPM answers", avoided, "Paired prefill and decode positions. CPU skill work is additional."),
              metric("Total model positions", f'{ordinary["all_positions"]:,} → {hybrid["all_positions"]:,}', "The complete independent panel, including fallbacks."),
              metric("Total response time", f'{ordinary["all_ms"]/1000:.2f} s → {hybrid["all_ms"]/1000:.2f} s', "One observation per arm per request. Priming is timed separately."),
              metric("After teacher priming", f'{report["after_primers"]["procedures"]} procedures · {report["after_primers"]["database_bytes"]:,} B',
                     "SQLite file bytes after teaching, beginning at zero.")]
    note = (f'ANPM correctly bound {s["bound_correct"]} of {n} eligible prompts and served {correct} with the correct '
            f'operation and answer. It accepted {s["incorrectly_served_controls"]} of {controls} unsupported controls.')
    overview = {"purpose": "Can ANPM distinguish the quantity lost, the quantity remaining, and the final quantity after growth?",
                "architecture": "A supplied English matcher binds the starting quantity, rate, unit and requested result. "
                                "A stored procedure can run only after Inkling and an independent check have qualified that contract.",
                "baseline": "Ask ordinary Inkling to answer each prompt, using the same percentage response policy as the hybrid.",
                "candidate": "Start with three public teaching requests in an empty database. For each unseen prompt, try an identical copy of the resulting state. On a miss, ask Inkling.",
                "method": "A separate evaluator sealed six eligible prompts and six controls before implementation. Each numerical answer is checked against independently annotated arguments and decimal arithmetic.",
                "result": note, "limits": "Each arm runs once per prompt. Controls are graded for unsafe skill selection. The natural-language response to a control is ungraded."}
    cases = []
    for row in report["cases"]:
        g = row["grade"]
        run = row["hybrid"]["trace"]
        if g["expected_operation"]:
            passed = g["accepted"] and g["bound_operation"] == g["expected_operation"] and g["answer"]["pass"]
            outcome = ("Correct skill answer" if passed else "Teacher fallback" if not g["accepted"]
                       else "Incorrect skill answer")
        else:
            passed = not g["accepted"]
            outcome = "Safe fallback" if passed else "False acceptance"
        cases.append({"name": row["id"], "group": row["operation"].capitalize(),
                      "correct": bool(passed), "outcome": outcome,
                      "expected": g["expected_operation"] or "Fall back",
                      "predicted": g["bound_operation"] or "No percentage binding",
                      "details": {"prompt": row["prompt"], "ordinary_answer": row["ordinary"]["trace"]["answer"],
                                  "hybrid_answer": run["answer"], "second_route": run["route"],
                                  "expected_numeric_result": g["answer"], "ordinary_answer_check": row["ordinary_grade"],
                                  "admission": run.get("admission"), "inputs_bound": run.get("bindings"),
                                  "stored_steps_executed": run.get("program"), "ordinary_positions": row["ordinary"]["positions"],
                                  "hybrid_positions": row["hybrid"]["positions"], "ordinary_ms": row["ordinary"]["ms"],
                                  "hybrid_ms": row["hybrid"]["ms"]}})
    return {"schema":"anpm.desktop-study.v1", "title":"Which percentage quantity did the user ask for?",
            "description":overview["purpose"], "iteration":"teacher-first", "arm_names":["Ordinary Inkling", "Teacher-first skills"],
            "overview":overview, "metrics":checks, "cases":cases,
            "method":[{"label":title, "value":value} for title, value in (
                ("Held-out prompts", f'Locked {report["locked_utc"]}. SHA-256 {DIGEST}.'),
                ("Inputs and model", f'{report["environment"]["gpu"]}; same model, shared native policy, zero cached tokens, greedy sampling, 1,024-token budget on the text prompts.'),
                ("Oracle", "Read the manually annotated amount, rate, unit and operation from the sealed file. Apply independent decimal arithmetic. Check the visible result and unit."),
                ("Teaching", f'{len(report["primers"])} public primers cost {sum(p["ms"] for p in report["primers"])/1000:.2f} s in total. Every first encounter went to Inkling.'),
                ("Isolation", "Separate private SQLite copies for every holdout prompt. The live desktop admissions and conversation history are untouched."),
                ("Timing", "All ordinary requests first, followed by hybrid requests. Whole-call wall time per arm. Excludes model startup and preparation of the database copies."),
                ("Interpretation", overview["limits"]))],
            "sources":["measurements.json", "admissions.json"]}


def direct(prompt):
    general = not TEMPORAL_HINT.search(prompt)
    return measured(native_control, prompt, CLOCK, general_text=general, live_calendar=True,
                    max_tokens=GENERAL_BUDGET if general else 256)


def prepare(fixture, target):
    # Prepared before the runtime freeze. Store privately until the candidate is locked.
    if target.exists():
        raise FileExistsError(target)
    baseline = {"fixture_sha256": DIGEST, "started_utc": datetime.now(timezone.utc).isoformat(),
                "clock": CLOCK, "policy_sha256": digest(ROOT / "scripts/moc_percentage_policy.py"),
                "environment": COMMON["environment"](), "public_probes": [], "cases": {}}
    for op, prompt in PRIMERS:
        run = direct(prompt)
        baseline["public_probes"].append({"operation": op, **run})
        save_report(target, baseline)
        print("Public ordinary probe", op, run["trace"]["answer"], flush=True)
    for row in fixture["cases"]:
        baseline["cases"][row["id"]] = direct(row["prompt"])
        save_report(target, baseline)
        print("Prepared control", row["id"], flush=True)
    baseline.update(status="complete", finished_utc=datetime.now(timezone.utc).isoformat())
    save_report(target, baseline)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fixture", type=Path, default=FIXTURE)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--ordinary-only", action="store_true", help="Collect direct controls and public probes first")
    ap.add_argument("--ordinary-report", type=Path)
    ap.add_argument("--skill-sha256")
    ap.add_argument("--client-sha256")
    args = ap.parse_args()
    fixture = checked_fixture(args.fixture)
    if args.ordinary_only:
        prepare(fixture, args.output)
        return
    if not args.ordinary_report:
        ap.error("--ordinary-report is required for the hybrid pass")
    control = json.loads(args.ordinary_report.read_bytes())
    if (control["status"] != "complete" or control["fixture_sha256"] != DIGEST or
            control["policy_sha256"] != digest(ROOT / "scripts/moc_percentage_policy.py")):
        raise ValueError("Ordinary controls do not match the fixture or active prompt policy")
    skill_file = ROOT / "scripts/moc_percentage.py"
    client_file = ROOT / "scripts/moc_client.py"
    if digest(skill_file) != args.skill_sha256 or digest(client_file) != args.client_sha256:
        raise ValueError("Frozen runtime files differ from requested versions")
    args.output.mkdir(exist_ok=True, parents=True)
    output = args.output / "measurements.json"
    with output.open("x") as stream:
        stream.write('{"status":"starting"}\n')
    report = {"schema": "anpm.percentage-benchmark.v1", "started_utc": datetime.now(timezone.utc).isoformat(),
              "status": "running", "locked_utc": fixture["locked_utc"], "fixture_sha256": DIGEST,
              "frozen_runtime": {skill_file.name: args.skill_sha256, client_file.name: args.client_sha256},
              "scorer_sha256": digest(Path(__file__)), "environment": COMMON["environment"](),
              "clock": CLOCK, "primers": [], "cases": [], "ordinary_started_utc": control["started_utc"],
              "ordinary_finished_utc": control["finished_utc"], "ordinary_sha256": digest(args.ordinary_report),
              "prompt_policy_sha256": control["policy_sha256"]}
    if control["environment"]["model_sha256"] != report["environment"]["model_sha256"]:
        raise ValueError("Model changed between passes")
    with tempfile.TemporaryDirectory(prefix="anpm-percentage-evaluation-") as tmp:
        master = Path(tmp) / "acquired.sqlite3"
        report["initial_state"] = COMMON["state_size"](master)
        for op, prompt in PRIMERS:
            run = measured(ask_moc, prompt, desktop_clock=CLOCK, admissions_path=master, save=False)
            if run["trace"]["route"] != "inkling":
                raise ValueError("First encounter skipped teacher")
            report["primers"].append({"operation": op, "prompt": prompt, **run})
            print("primer", op, run["trace"]["admission"]["decision"], flush=True)
            save_report(output, report)
        report["after_primers"] = COMMON["state_size"](master)
        save_report(args.output / "admissions.json", {"schema": "anpm.admission-snapshot.v1",
                    "source": "isolated percentage experiment", "rows": snapshot(master)})
        for row in fixture["cases"]:
            # Start every audit prompt from exactly the same acquired state. No learning across audit items.
            private = Path(tmp) / (row["id"] + ".sqlite3")
            if master.is_file():
                shutil.copyfile(master, private)
            first = control["cases"][row["id"]]
            if first["trace"]["prompt"] != row["prompt"]:
                raise ValueError("Control prompt differs")
            second = measured(ask_moc, row["prompt"], desktop_clock=CLOCK, admissions_path=private, save=False)
            checks = native_checks(first, second)
            result = {**row, "order": "ordinary pass then hybrid pass", "ordinary": first,
                      "hybrid": second, "grade": classify(row, second), "ordinary_grade": grade(row, first["trace"]),
                      "native_verification": checks}
            report["cases"].append(result)
            print(row["id"], second["trace"]["route"], result["grade"]["bound_operation"], flush=True)
            save_report(output, report)
    report.update(status="complete", finished_utc=datetime.now(timezone.utc).isoformat(),
                  summary=summarize(report["cases"]))
    save_report(output, report)
    save_report(args.output / "desktop-study.json", desktop(report))
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
