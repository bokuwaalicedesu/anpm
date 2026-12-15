"""Project measured request plans and consolidation reports into native desktop views."""
from pathlib import Path

from desktop_style import duration

PLANNER_REPORT = "2026-12-12-conditional-planner/results.json"
SLEEP_REPORT = "2026-12-12-sleep-selection/results.json"
OVEN_EXAMPLE = ("Read the oven temperature in Fahrenheit. If it is above 400 °F, I need seven bags of oats. "
                "Otherwise I need three. At $6.55 per bag, what is the temperature, bag count and subtotal?")
OVEN_PHOTO = Path(__file__).resolve().parents[1] / "benchmarks/context-roots/oven-images/c205.png"


def words(value):
    return str(value).replace("_", " ").strip()


def pretty_value(value):
    if value is None:
        return ""
    if isinstance(value, dict) and set(value) == {"value", "unit"}:
        return f"{value['value']} {value['unit']}"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, dict):
        return " · ".join(f"{words(k)} = {pretty_value(v)}" for k, v in value.items())
    if isinstance(value, list):
        return ", ".join(pretty_value(n) for n in value)
    return str(value)


def recorded_route(row):
    route = row.get("execution_route") or row.get("route", "")
    return {"moc": "ANPM only", "inkling": "ANPM → Inkling fallback",
            "hybrid": "ANPM + Inkling"}.get(route, route or "Unrecorded")


def step_result(step):
    value = pretty_value(step.get("value"))
    if step["op"] == "resolve_subtotal" and step.get("method"):
        return {"root_lookup": "Discovered in retail root", "dendrite": "Followed saved dendrite"}.get(step["method"], words(step["method"]))
    if step.get("unit") in ("C", "F") and step["op"] == "read_oven" and value:
        return f"{value} °{step['unit']}"
    if step.get("unit") == "bags" and value:
        return f"{value} bags of {step.get('item', 'oats')}"
    if step["op"] == "multiply_price" and value and step.get("currency"):
        return f"{step['currency']} {value}"
    return value or words(step.get("reason", ""))


def planner_step_fields(step):
    fields = [("Operation", words(step["op"])), ("Status", words(step["status"]).capitalize())]
    if step.get("method"):
        fields.append(("Pathway resolution", step_result(step)))
    for key, value in step.items():
        if key in ("op", "status", "method") or value is None or (key == "value" and value == step.get("node_id")):
            continue
        name = {"inputs": "Bound inputs", "value": "Produced value", "method": "Pathway resolution",
                "endpoint": "Resolved endpoint", "reason": "Reason"}.get(key, words(key).capitalize())
        fields.append((name, pretty_value(value)))
    return fields


def planner_row(row, control=None):
    plan = row.get("planner") or {}
    steps = plan.get("steps", [])
    positions = f"{row['prompt_rows']} + {row['decode_rows']}"
    details = [("Request", row["prompt"]), ("Answer", row.get("answer") or "No visible answer"),
               ("Expected", pretty_value(row.get("expected"))), ("Answering route", recorded_route(row)),
               ("Full request time", duration(row["wall_ms"])), ("Inkling prompt + decode positions", positions)]
    if row.get("reason"):
        details.append(("Routing decision", row["reason"]))
    if row.get("checks"):
        details.append(("Checks", "\n".join(f"{words(key)} · {'pass' if ok else 'fail'}" for key, ok in row["checks"].items())))
    if control:
        details += [("Same prompt · Inkling only", f"{duration(control['wall_ms'])} · {control['prompt_rows']} prompt + "
                     f"{control['decode_rows']} decode positions"), ("Inkling-only answer", control["answer"])]
    if plan:
        details += [("Directory lookups / existing dendrite hits",
                     f"{plan.get('directory_lookups', 0)} / {plan.get('dendrite_hits', 0)}")]
    return dict(values=(words(row["name"]), duration(control["wall_ms"]) if control else "—", duration(row["wall_ms"]),
                        recorded_route(row), positions,
                        {True: "Pass", False: "Fail"}.get(row.get("passed"), "Pending")), details=details,
                steps=[(s["op"], s["status"], step_result(s),
                        planner_step_fields(s)) for s in steps])


def load_planner(study, report):
    study.iteration = "request-planner"
    study.arm_names = ("Earlier whole-request dispatch", "Conditional request planner")
    cases = report["cases"]
    scored = [row for row in cases if isinstance(row.get("passed"), bool)]
    count = sum(row["passed"] for row in scored)
    study.overview = dict(
        purpose="Can a request use the oven reading to choose the quantity for a separate retail calculation?",
        architecture="Typed results travel between the oven, temperature and retail paths. A known condition enables one branch.",
        baseline="The earlier two-domain probe sent the entire question and OCR evidence to Inkling.",
        candidate="The planner binds a supplied price and the selected bag count to the subtotal operation.",
        method="Inspect each request, its branch decisions, pathway lookups and counted teacher positions.",
        result=(f"{count} of {len(scored)} scored requests passed their checks." if scored
                else f"{len(cases)} observations recorded. Scoring is pending."),
        limits="Timing scope is the measured request. OCR, model fallback and warm local lookup involve different work.")
    control = report.get("baseline")
    # The scored bypass belongs to the first frozen prompt AND its photo. An
    # identical question on a changed or missing photo is a different workload.
    control_prompt = control.get("prompt", OVEN_EXAMPLE) if control else None
    study.inspection = dict(title="Request traces", headings=[("Request", 245), ("Inkling only", 92),
                            ("ANPM enabled", 105), ("Route used", 175), ("Model positions (ANPM run)", 165), ("Grade", 54)],
                            rows=[planner_row(row, control if i == 0 and row["prompt"] == control_prompt else None)
                                  for i, row in enumerate(cases)])
    if control:
        study.metric("Scored second bypass", duration(control["wall_ms"]), "Same photo and prompt · Includes OCR and full Inkling inference")
    study.procedure("Timing columns", "The Inkling-only column uses the scored second bypass for its matching prompt. "
                    "Model positions in the table refer to the ANPM-enabled request.")
    for row in cases:
        study.metric(words(row["name"]), duration(row["wall_ms"]),
                     f"{recorded_route(row)} · {row['prompt_rows']} prompt + {row['decode_rows']} decode")
    study.procedure("Trace", "Select a request and then a step to inspect its actual bindings and result.")
    study.sources = [name for name in ("README.md", "results.json", "panel.json", "control.json", "study.py") if (study.folder / name).is_file()]


def microseconds(value):
    return "Unmeasured" if value is None else f"{value:,.2f}"


def load_sleep(study, report):
    study.iteration = "sleep-selection"
    study.arm_names = ("Current representation", "Proposed arrangements")
    summary = report["summary"]
    rows = []
    protocol = report.get("protocol", {})
    for entry in report["candidates"]:
        winner = entry["id"] == summary["winner"]
        verdict = "Selected" if winner else "Eligible" if entry["eligible"] else "Rejected"
        fields = [("Selection decision", entry["reason"]),
                  ("Shared helpers", ", ".join(words(name) for name in entry["helpers"]) or "None"),
                  ("Logical nodes checked", entry["logical_nodes_checked"]),
                  ("Behavior verified", "Yes" if entry["verified"] else "No"),
                  ("Proposed by Inkling", pretty_value(entry["teacher_suggested"])),
                  ("Resident size of measured layout", f"{entry['packed_bytes']:,} B")]
        if entry.get("usable_native_bytes") is not None:
            fields.append(("Allocator-reported usable size", f"{entry['usable_native_bytes']:,} B"))
        if entry.get("charges"):
            fields.append(("Layout accounting", "\n".join(f"{words(k)}   {v:,}" + (" operations" if k == "helper_reference_opcodes" else " B")
                                                        for k, v in entry["charges"].items())))
        if protocol.get("p95_limit_us") is not None:
            fields.append(("Maximum qualifying p95", f"{protocol['p95_limit_us']:,.2f} µs"))
        rows.append(dict(values=(entry["label"], f"{entry['packed_bytes']:,}", f"{entry['net_bytes_saved']:+,}",
                                 microseconds(entry["p50_us"]), microseconds(entry["p95_us"]), verdict), details=fields))
    study.overview = dict(
        purpose="Can equivalent numerical pathways share storage without changing their answers or slowing requests?",
        architecture="A sleep pass examines a snapshot of the learned pathways, constructs competing layouts and qualifies them offline.",
        baseline="The current arrangement participates in the same comparison as every proposed rewrite.",
        candidate="Candidate byte totals charge the shared helpers and replacement references.",
        method="Inspect the measured layouts, verification and tail latency before the selection decision.",
        result=f"{'Published' if summary['published'] else 'Report only'} · "
               f"{summary['incumbent_bytes']:,} B to {summary['winner_bytes']:,} B · "
               f"net saving {summary['net_bytes_saved']:,} B. {summary['reason']}",
        limits="The report ranks shadow layouts. Resident figures apply to the execution snapshot. The growing store has separate costs.")
    study.inspection = dict(title="Candidate layouts", headings=[("Arrangement", 290), ("Bytes", 81),
                            ("Bytes saved", 95), ("p50 µs", 95), ("p95 µs", 95), ("Decision", 110)], rows=rows)
    study.metric("Snapshot", f"{summary['source_pathways']} pathways", "Source for all candidate arrangements")
    study.metric("Selected arrangement", summary["winner"], summary["reason"])
    study.metric("Selected size", f"{summary['winner_bytes']:,} B",
                 f"Incumbent {summary['incumbent_bytes']:,} B · net saving {summary['net_bytes_saved']:,} B")
    study.metric("Teacher work", f"{summary['teacher_positions']} positions", "Recorded proposal generation")
    if protocol.get("p95_tolerance") is not None:
        study.procedure("Tail latency gate", f"The calibrated tolerance was {protocol['p95_tolerance']:.1%} above the incumbent p95.")
    if report.get("discovery"):
        found = report["discovery"]
        study.procedure("Search priority", " → ".join(words(s) for s in found.get("scan_order", [])))
        study.procedure("New groups proposed only by Inkling", pretty_value(found.get("teacher_incremental_verified_groups")))
    study.procedure("Qualification", f"Sealed evaluation passed: {pretty_value(summary['sealed_pass'])}")
    study.procedure("Publication", "Published" if summary["published"] else "Report only · live storage was preserved")
    study.sources = [name for name in ("README.md", "results.json", "protocol.md") if (study.folder / name).is_file()]
