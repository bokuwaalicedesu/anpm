"""Display a serving trace and its separately measured phrase qualification."""
import json

from moc_nomination_view import comparison_name, positions, wall_time
from moc_plan_inspector import planner_step_fields, recorded_route, step_result, words

PHRASE_REPORT = "2026-12-12-fallback-phrases/results.json"

PHRASE_STATUS = {
    "hit": "Learned phrase hit",
    "queued": "Lesson queued",
    "qualified": "Qualified",
    "admitted": "Admitted",
    "rejected": "Rejected",
    "deferred": "Phrase deferred",
    "pending": "Lesson pending",
    "known": "Previously qualified",
    "unseen": "Unknown wording",
}


def phrase_fields(binding):
    """Readable fields shared by the live inspector and the experiment archive."""
    status = binding.get("status")
    fields = []
    if status:
        fields.append(("Phrase decision", PHRASE_STATUS.get(status, words(status).capitalize())))
    if binding.get("cue"):
        fields.append(("Comparison wording", binding["cue"]))
    if binding.get("label"):
        fields.append(("Bound comparison", comparison_name(binding["label"])))
    if binding.get("context_key"):
        context = binding["context_key"]
        if context.startswith("oven-oats-conditional.v1/"):
            unit = context.split("/")[1].split(".")[-1]
            fields.append(("Where the binding applies", f"Current oven reading and threshold in °{unit}, two bag counts, quoted USD per bag."))
        else:
            fields.append(("Where the binding applies", words(context)))
    if binding.get("reason"):
        fields.append(("Reason", binding["reason"]))
    if binding.get("observation_ms") is not None:
        fields.append(("Foreground lesson handling", wall_time(binding["observation_ms"])))
    return fields


def expected_result(expected):
    if expected["intent"] == "defer":
        return "Defer and leave the comparison unresolved."
    return (f"{comparison_name(expected['operator'])} chooses "
            f"the {'true' if expected['choice'] else 'false'} branch. "
            f"{expected['temperature']} °F, {expected['bags']} bags, USD {expected['subtotal']}.")


def serve_row(row):
    binding = row.get("lesson") or {}
    status = binding.get("status", "")
    name = words(row["name"])
    grade = row["grade"]
    route = {"moc": "ANPM only", "inkling": "Inkling fallback", "hybrid": "ANPM + Inkling"}.get(row["route"], recorded_route(row))
    comparison = PHRASE_STATUS.get(status, words(status).capitalize())
    if not binding:
        comparison = "Learning disabled" if row.get("key") == "baseline" else "Outside phrase frame"
    plan = (row.get("planner") or {}).get("steps", [])
    details = [("Request", row["prompt"]), ("Answer", row.get("answer") or "No answer recorded"),
               ("Expected", expected_result(row["expected"])), ("Answered by", recorded_route(row)),
               ("Time to serve", wall_time(row["wall_ms"])), ("Foreground Inkling positions", positions(row))]
    details.extend(phrase_fields(binding))
    if row.get("reason"):
        details.append(("Routing decision", row["reason"]))
    if row.get("initial") and row.get("final"):
        before, after = row["initial"], row["final"]
        details.append(("Admitted phrases, before → after worker settles", f"{before['admitted']} → {after['admitted']}"))
    if row.get("settled_ms") is not None:
        details.append(("Elapsed through background settlement", wall_time(row["settled_ms"])))
    return dict(values=(name, route, comparison or "—", wall_time(row["wall_ms"]), positions(row), grade),
                details=details, steps=[(s["op"], s["status"], step_result(s), planner_step_fields(s)) for s in plan])


def load_phrases(study, report):
    study.iteration = "fallback-phrases"
    study.arm_names = ("First encounter", "After qualification")
    cases = report["cases"]
    rows = [serve_row(c) for c in cases]
    training = report["training"]
    study.inspection = dict(title="Serving trace", headings=[("Request", 220), ("Answered by", 168),
        ("Phrase decision", 137), ("Request time", 97), ("Inkling positions", 153), ("Result", 122)], rows=rows)
    study.cases_title = "Background lessons"
    local = sum(c.get("route") == "moc" and c.get("correct") is True for c in cases)
    passed = sum(c.get("correct") is True for c in cases)
    scored = sum(isinstance(c.get("correct"), bool) for c in cases)
    lessons = f"{len(training)} background lesson{'s' if len(training) != 1 else ''} recorded."
    study.overview = dict(
        purpose="Can ANPM learn an unfamiliar temperature comparison from an Inkling fallback and use it when the numbers change?",
        architecture="The conditional planner can look up a qualified phrase within a specific oven and retail context. The saved comparison selects a branch using this request’s own values.",
        baseline="On the first encounter, a missing comparison can send the full request to Inkling. The serving trace records who answered each request.",
        candidate="A background worker tests a possible meaning. A later compatible request can use the stored comparison and the existing oven and subtotal pathways.",
        method="Read Serving trace in request order. Select a request to inspect the wording, answer and execution. Background lessons lists the separate Inkling work that qualified or withheld a binding.",
        result=f"{passed} of {scored} scored requests passed. ANPM answered {local} correctly on its own. {lessons}",
        limits="These requests exercise conditional temperature comparisons. Each request time and each teaching time describes one observation.")
    study.procedure("Reading the two clocks", "Request time measures the visible response. Qualification uses separate Inkling probes. Its time and positions appear with the lesson.")
    pilot_path = study.folder / "pilot.json"
    if pilot_path.is_file():
        pilot = json.loads(pilot_path.read_text(encoding="utf-8"))
        stats = pilot["summary"]
        study.procedure("Earlier trial", f"{stats['passed']} of {stats['cases']} passed with the original answer verifier. "
                        "Inkling gave the requested fields for “exceeds” using an extra gate explanation. The verifier withheld that observation. "
                        "The revised trial accepts additional checked answer formats. Its final transfer prompt changes the wording outside the comparison.")
    for row in cases:
        study.metric(words(row["name"]), wall_time(row["wall_ms"]), f"{recorded_route(row)} · {positions(row)} foreground")
    if report.get("final"):
        old, new = report["initial"], report["final"]
        study.metric("Packed phrase index", f"{old['packed_binding_bytes']:,} → {new['packed_binding_bytes']:,} B",
                     "Resident decision payload. Interpreter, process and allocator overhead are outside this count.")
        study.metric("Phrase evidence on SSD", f"{old['receipt_bytes']:,} → {new['receipt_bytes']:,} B",
                     "Durable qualification receipts for this study’s store.")
    for i, item in enumerate(training, 1):
        status = item["status"]
        decision = PHRASE_STATUS.get(status, words(status).capitalize())
        qualification = item["qualification"]
        details = {}
        lesson_ms = qualification["qualification_ms"]
        teacher_work = qualification["probe_positions"]
        ordinary = qualification["ordinary"]
        details["why_this_decision"] = qualification["reason"]
        details["qualification_time"] = wall_time(lesson_ms)
        details["additional_background_positions"] = f"{teacher_work:,}"
        details["original_answer_positions_already_in_serving_trace"] = positions(ordinary)
        details["total_teacher_positions_including_original_answer"] = f"{qualification['teacher_positions']:,}"
        details["original_visible_answer"] = ordinary["answer"]
        details.update(phrase_fields({"context_key":item["context"]}))
        for j, probe in enumerate(qualification["probes"], 1):
            comparisons = []
            for sample in probe["rows"]:
                comparisons.append(f"{sample['reading']} °{sample['unit']} against {sample['threshold']} °{sample['unit']}")
            details[f"probe_{j}"] = (" · ".join(comparisons) + f"\nInkling returned {probe['answer']}. "
                                      f"{positions(probe)}, {wall_time(probe['wall_ms'])}.")
        study.cases.append(dict(name=f"lesson-{i}", title=item.get("cue") or f"Lesson {i}",
            group="Background qualification", outcome=decision, expected=None,
            route_explanation=f"“{item['cue']}” · {decision.lower()} after {len(qualification['probes'])} probes, "
                              f"{teacher_work:,} additional Inkling positions and {wall_time(lesson_ms)}.",
            predicted=comparison_name(item.get("label")), correct=None, details=details))
        study.metric(f"Teach “{item.get('cue') or 'comparison'}”", wall_time(lesson_ms),
                     f"{decision} · {teacher_work:,} additional Inkling positions")
    study.sources = [p.name for p in sorted(study.folder.iterdir()) if p.suffix in (".json", ".jsonl", ".md", ".py")]
