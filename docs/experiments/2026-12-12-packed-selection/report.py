"""Build the desktop study and human-readable result table from completed worker receipts."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = {"local":"Unshared", "percentage_amount":"Share the percentage amount",
         "rate_fraction":"Share the rate fraction", "percentage_amount+rate_fraction":"Share both calculations",
         "nested_percentage_amount+rate_fraction":"Nest both shared calculations"}
ARMS = {"growing":"Ordinary growing store", "active-flat":"Already serving a packed graph"}


def read(file):
    return json.loads(file.read_bytes())


def report():
    metrics, cases, lines, summaries = [], [], [], []
    sources = ["README.md", "protocol.md", "exercise.py", "report.py"]
    for folder, arm in ARMS.items():
        base = HERE / folder
        outcome = read(base / "outcome.json")
        evidence = base / outcome["bundle"]
        decision = read(evidence / "decision.json")
        primary = read(evidence / "results.json")
        result = read(base / "after-qualification.json")
        action = "Published" if outcome["published"] else "Retained incumbent"
        summaries.append(f"{arm}: {action.lower()}, {outcome['before_bytes']} → {outcome['after_bytes']} B.")
        metrics.append(dict(label=arm, value=f"{outcome['before_bytes']} → {outcome['after_bytes']} B", scope=action))
        for attempt in [*decision["deployment_attempts"], decision]:
            if not attempt.get("measured"):
                continue
            layout = attempt["selected_shadow"].removeprefix("direct:")
            old, new = [attempt["measured"][k]["public_p95_us"] for k in ("baseline", "candidate")]
            direct_cap = primary["summary"]["p95_limit_us"]
            serving_cap = old * (1 + primary["protocol"]["tolerance"])
            packed = attempt["candidate_packed_bytes"]
            passed = attempt["eligible"]
            checks = primary["checks"]["by_candidate"][attempt["selected_shadow"]]
            passed_checks = sum(c["passed"] for c in checks)
            outcome_label = "Published" if passed else "Failed " + ", ".join(k.replace("_"," ") for k,v in attempt["gates"].items() if not v)
            line = f"| {arm} | {NAMES.get(layout, layout)} | {packed} | {old:.1f} | {new:.1f} | {direct_cap:.1f} | {serving_cap:.1f} | {outcome_label} |"
            lines.append(line)
            case = dict(name=NAMES.get(layout, layout), group=arm, expected="Smaller graph, equivalent behavior and p95 within both limits",
                        predicted=outcome_label, correct=None, outcome=outcome_label, details={
                        "Packed graph":f"{outcome['before_bytes']} → {packed} B",
                        "Held-out checks":f"{passed_checks} / {len(checks)}",
                        "Serving request p95":f"{old:.1f} → {new:.1f} µs",
                        "Primary / serving p95 limits":f"{direct_cap:.1f} / {serving_cap:.1f} µs",
                        "Sleep teacher positions":result["teacher_positions"]})
            cases.append(case)
        sources.extend(str((base / file).relative_to(HERE)) for file in
                       ("before-qualification.json","after-qualification.json","next-cycle.json","outcome.json"))
        sources.extend(str((evidence / file).relative_to(HERE)) for file in ("results.json","decision.json"))
    summary = " ".join(summaries)
    panel = dict(schema="anpm.desktop-study.v1", iteration="automatic-sleep",
                 title="Selecting a smaller packed graph", description="Does the smallest correct graph meet the public inference latency limit?",
                 overview=dict(purpose="Test sleep selection using complete executable graph bytes as the memory score.",
                 architecture="A background worker proposes shared calculations. The independent qualifier measures the same pathways and actual serving mode.",
                 baseline="The unshared 766-byte graph across 15 pathways, served first by the ordinary growing store and separately by a staged packed generation.",
                 candidate="Smaller arrangements of those same pathways. Each candidate executes against the same questions and inputs.",
                 method="Compare each candidate’s public p95 with both the primary benchmark limit and the paired incumbent tolerance. Memory diagnostics have zero weight.",
                 result=summary, limits="One frozen store and workload. The calibration depends on host timing. The staged incumbent represents a system already using generation leases."),
                 metrics=metrics,cases=cases,method=[dict(label="Packed bytes",value="Full header, directory, shared definitions, node programs and operand data."),
                     dict(label="Admission",value="Checked layouts compete in ascending byte order. Keep the incumbent when no strictly smaller layout qualifies."),
                     dict(label="Latency",value="Median worker p95 from three fresh untraced workers per serving arm. A separate traced process collects memory diagnostics.")],
                 sources=sources,arm_names=["Serving incumbent","Smaller challenger"])
    (HERE/"desktop-study.json").write_text(json.dumps(panel,indent=2,ensure_ascii=False)+"\n")
    return summary, "\n".join(lines)


if __name__ == "__main__":
    print(*report(), sep="\n")
