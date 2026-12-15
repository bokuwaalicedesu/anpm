"""Compare frozen percentage binders with an independently annotated exact-arithmetic oracle."""
import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import random
import re
import statistics
import time

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "benchmarks/frozen/moc_percentage_v1.py"
NEW = ROOT / "scripts/moc_percentage.py"
KNOWN = ROOT / "benchmarks/moc-percentage-locked-v1.json"
FRESH = ROOT / "benchmarks/moc-percentage-binding-transfer-v1.json"
OLD_SHA = "2deb65e76a7bb46d7c55445397f90fa3162a23d40bad54eb1f7b2be22134a4d2"
KNOWN_SHA = "608073079541a145707b758ee5ffd29d078f09a71ba7bc3283a835383911abb0"
FRESH_SHA = "cfa40058defba9ca9864eb665c08dab0a01fa004552e6edc632421eea1f6d4e2"
CANDIDATE_LOCKED_UTC = "2026-12-07T10:53:33+00:00"
SHARED_SOURCES = {
    ROOT / "scripts/moc_temperature.py": "210e79faa5a61e78e148f8dd287372a7ac5d57acd9e1785aa541267543be273f",
    ROOT / "scripts/moc_percentage_policy.py": "82d3204e800b49cc85f3ea405d78a910f29deedfca65b398ae569d055216cd4b",
}
KNOWN_OP = {"lost": "amount_lost", "remaining": "remaining", "increased": "increased_final", "abstain": None}
OPERATIONS = {"amount_lost", "remaining", "increased_final"}
ROUNDS = 60


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pin(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Hash mismatch for {path}")


def model(path, sha, name):
    pin(path, sha)
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_panel(path, sha, name):
    pin(path, sha)
    fixture = json.loads(path.read_bytes())
    rows = []
    for case in fixture["cases"]:
        operation = KNOWN_OP[case["operation"]] if name == "known" else case["operation"]
        if operation and operation not in OPERATIONS:
            raise ValueError("Unexpected fixture operation")
        expected = ({k: case[k] for k in ("base", "rate", "unit")} | {"operation": operation}) if operation else None
        rows.append({"id": case["id"], "panel": name, "prompt": case["prompt"], "expected": expected,
                     "reason": case.get("reason")})
    if len(rows) != 12 or len({r["id"] for r in rows}) != len(rows) or sum(r["expected"] is None for r in rows) != 6:
        raise ValueError("Expected six eligible cases and six controls with unique IDs")
    return rows


def target(expected):
    initial = Fraction(expected["base"])
    change = initial * Fraction(expected["rate"]) / 100
    return {"amount_lost": change, "remaining": initial - change, "increased_final": initial + change}[expected["operation"]]


def decision(m, prompt, expected):
    bound = m.bind(prompt)
    if bound is None:
        return {"bound": None, "exact": expected is None, "outcome": "Correct abstention" if expected is None
                else "Missed eligible request"}
    contract = m.contract(bound)
    program = m.compose(bound)
    text, result = m.execute(program, bound)
    unit_value = re.match(r"^\s*([-+]?\d+(?:\.\d+)?(?:/\d+)?)\s+([A-Za-z]+)\b", text)
    slots_ok = bool(expected and contract["domain"] == "percentage_change"
                    and all(bound[key] == expected[key] for key in ("operation", "unit"))
                    and all(Fraction(bound[key]) == Fraction(expected[key]) for key in ("base", "rate")))
    value_ok = bool(expected and Fraction(result) == target(expected) and unit_value
                    and Fraction(unit_value[1]) == target(expected) and unit_value[2] == expected["unit"])
    exact = slots_ok and value_ok
    outcome = ("Incorrect acceptance" if expected is None else
               "Bound and correct" if exact else "Wrong binding or result")
    return {"bound": bound, "root": contract["domain"], "op_sequence": program, "answer": text,
            "numeric_result": str(result), "slots_correct": slots_ok, "value_correct": value_ok,
            "exact": exact, "outcome": outcome}


def summarize(rows, arm):
    positives = [r for r in rows if r["expected"]]
    controls = [r for r in rows if r["expected"] is None]
    return {"eligible": len(positives), "exact": sum(r[arm]["exact"] for r in positives),
            "wrong_positive_binding": sum(bool(r[arm]["bound"]) and not r[arm]["exact"] for r in positives),
            "missed_eligible": [r["id"] for r in positives if not r[arm]["bound"]],
            "controls": len(controls), "false_accepts": sum(r[arm]["bound"] is not None for r in controls),
            "correct_abstentions": sum(r[arm]["exact"] for r in controls)}


def measure(models, rows):
    # One warm pass per model; alternate first model within each randomized pair.
    for m in models.values():
        for row in rows:
            m.bind(row["prompt"])
    times = {k: [] for k in models}
    order = list(range(len(rows)))
    arms = list(models)
    rng = random.Random(8891)
    for cycle in range(ROUNDS):
        rng.shuffle(order)
        for i, idx in enumerate(order):
            prompt = rows[idx]["prompt"]
            for key in (arms if (cycle+i) % 2 == 0 else reversed(arms)):
                begin = time.perf_counter_ns()
                models[key].bind(prompt)
                times[key].append((time.perf_counter_ns() - begin) / 1000)
    return {k: {"n": len(t), "median_us": statistics.median(t),
                "p95_us": statistics.quantiles(t, n=100, method="inclusive")[94]} for k, t in times.items()}


def describe(output):
    b = output.get("bound")
    if b is None:
        return "Declined"
    return (f"{b['operation'].replace('_', ' ')} · {b['base']} {b['unit']} at {b['rate']}% "
            f"· {output['answer']}")


def desktop(report):
    panels = report["panels"]
    metrics, cases = [], []
    for name, label in (("known", "Known panel"), ("fresh", "Fresh panel")):
        a, b = (panels[name][side] for side in ("before", "after"))
        for title, key, n, what in (
                ("eligible requests", "exact", b["eligible"], "Correct domain, operation, inputs, and numerical result with units."),
                ("controls correctly declined", "correct_abstentions", b["controls"], "Any binding on a control is a false acceptance.")):
            metrics.append({"label": f"{label} · {title}", "value": f'{a[key]}/{n} → {b[key]}/{n}', "scope": what})
    timing = report["warm_cpu"]
    for title, key in (("Warm binding time · median", "median_us"), ("Warm binding time · p95", "p95_us")):
        metrics.append({"label":title, "value": f'{timing["before"][key]:.1f} → {timing["after"][key]:.1f} µs',
                        "scope": "Elapsed time to match a prompt and bind its arguments on CPU. Model and graph execution are outside this timer."})
    for row in report["cases"]:
        gold = row["expected"]
        cases.append({"name": row["id"], "group": f'{row["panel"].title()} · {"eligible" if gold else "control"}',
                      "expected": f'{gold["operation"].replace("_", " ")} · {row["expected_numeric"]} {gold["unit"]}'
                                  if gold else "Decline this request",
                      "predicted": describe(row["after"]), "correct": row["after"]["exact"],
                      "outcome": row["after"]["outcome"],
                      "details":{"prompt":row["prompt"], "earlier_binder":describe(row["before"]),
                                 "earlier_outcome":row["before"]["outcome"], "revised_outcome":row["after"]["outcome"],
                                 "expected_slots":gold, "revised_slots":row["after"]["bound"],
                                 "controls_policy":row["reason"] if not gold else None}})
    result = " ".join(
        f'{name.title()} eligible requests went from {v["before"]["exact"]}/6 to {v["after"]["exact"]}/6. '
        f'False accepts went from {v["before"]["false_accepts"]}/6 to {v["after"]["false_accepts"]}/6.'
        for name, v in panels.items())
    method = ("Compare both frozen implementations on all 24 prompts. Compare the result to an independently "
              "annotated requested quantity, base, rate, unit and numerical oracle. Keep the known and fresh panels separate.")
    return {"schema":"anpm.desktop-study.v1", "iteration":"ram-pathways", "title":"Percentage binding before and after",
            "description":"Do alternative phrasings select the correct percentage pathway and arguments?",
            "arm_names":["Earlier percentage binder","Revised percentage binder"],
            "overview":{"purpose":"Can more phrasings reach the right percentage-change calculation while ambiguous requests still defer?",
                        "architecture":"A percentage binder checks the entire prompt for one requested quantity and its arguments. The qualified binding can then be passed to the executor.",
                        "baseline":"Published binder from the first percentage study.",
                        "candidate":"Revised binder tuned on the published six and their controls.",
                        "method":method,"result":result,
                        "limits":"Both binders use the same reference arithmetic. Timings cover only argument binding. The integration study measures teacher and graph execution. The small panels include previously known prompt structures."},
            "metrics":metrics,"cases":cases,
            "method":[{"label":"Study design","value":method},
                      {"label":"Fresh panel commitment","value":f'{report["fresh_locked_utc"]} · SHA-256 {FRESH_SHA}'},
                      {"label":"CPU timing","value":f'{ROUNDS} shuffled passes over 24 prompts. Alternate arm order per pair. Run one warm-up visit per prompt and model before timing.'},
                      {"label":"Scoring boundary","value":"Every bound request needs the correct percentage domain, operation, unit, base, rate, exact numerical result and visible unit-qualified value. A control passes when the binder declines."}],
            "sources":["binding-study.md","binding.json"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--candidate-sha256", required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    for path, source_hash in SHARED_SOURCES.items():
        pin(path, source_hash)
    models = {"before":model(OLD, OLD_SHA, "prior_percentage"), "after":model(NEW, args.candidate_sha256, "revised_percentage")}
    rows = load_panel(KNOWN, KNOWN_SHA, "known") + load_panel(FRESH, FRESH_SHA, "fresh")
    for r in rows:
        for k, m in models.items():
            r[k] = decision(m, r["prompt"], r["expected"])
        r["expected_numeric"] = str(target(r["expected"])) if r["expected"] else None
    panels = {name: {arm:summarize([r for r in rows if r["panel"] == name],arm) for arm in models}
              for name in ("known","fresh")}
    if (panels["known"]["before"]["exact"], panels["known"]["before"]["false_accepts"]) != (3, 0):
        raise RuntimeError("Historical baseline differs from its published outcome")
    report = {"schema":"anpm.percentage-binding-comparison.v1", "utc":datetime.now(timezone.utc).isoformat(),
              "fresh_locked_utc": json.loads(FRESH.read_bytes())["locked_utc"], "candidate_locked_utc": CANDIDATE_LOCKED_UTC, "panels":panels,"cases":rows,
              "warm_cpu":measure(models,rows), "python":platform.python_version(), "kernel":platform.release(),
              "source_sha256":{str(p.relative_to(ROOT)):digest(p) for p in (OLD,NEW,KNOWN,FRESH,*SHARED_SOURCES,Path(__file__).resolve())},
              "bank_versions":{k:m.BANK for k,m in models.items()}}
    args.output.mkdir(parents=True, exist_ok=True)
    for key,data in (("binding.json",report),("desktop-study.json",desktop(report))):
        with (args.output / key).open("x",encoding="utf-8") as out:
            json.dump(data,out,ensure_ascii=False,indent=2)
            out.write("\n")
    print(json.dumps(panels,indent=2))


if __name__ == "__main__":
    main()
