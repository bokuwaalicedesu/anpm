"""Present paired learned-router observations in the native experiment browser."""
import json
from collections import Counter

from desktop_style import duration
from moc_plan_inspector import recorded_route, words

NOMINATION_REPORT = "2026-12-12-next-concept/evaluation.json"
OPERATORS = {"GT": "Above (>)", "GE": "At least (≥)", "LT": "Below (<)", "LE": "At most (≤)", "X": "Abstain"}


def comparison_name(label):
    return OPERATORS.get(str(label).upper(), label or "—")


def wall_time(ms):
    return f"{ms / 1000:.2f} s" if ms is not None and ms >= 1000 else duration(ms)


def positions(arm):
    prompt, decode = arm.get("prompt_rows"), arm.get("decode_rows")
    return "Unmeasured" if prompt is None or decode is None else f"{prompt:,} prompt + {decode:,} decode"


def nomination(arm):
    return arm.get("nomination") or arm.get("concept_nomination") or (arm.get("planner") or {}).get("nomination") or {}


def predicted(arm):
    decision = nomination(arm)
    if decision.get("decision") == "abstained":
        return "Abstained"
    if decision.get("decision") == "accepted":
        return comparison_name(decision["label"])
    return "Not invoked"


def learner_fields(arm):
    proposal = nomination(arm)
    if not proposal:
        return [("Learned comparator", "The saved request has no learned nomination.")]
    fields = [("Learned decision", predicted(arm))]
    if proposal.get("cue"):
        fields.append(("Bound wording", proposal["cue"]))
    if proposal.get("reason"):
        fields.append(("Why the router made this decision", proposal["reason"]))
    if "witnessed" in proposal:
        fields.append(("Normalized wording in qualified lessons", "Yes" if proposal["witnessed"] else "No"))
    if proposal.get("composed"):
        fields.append(("Combined learned evidence", " · ".join(str(proposal[k]) for k in ("base_cue", "modifier") if proposal.get(k))))
    if proposal.get("scores"):
        fields.append(("Candidate scores", "    ".join(
            f"{key} {value:.3f}" for key, value in sorted(proposal["scores"].items(), key=lambda pair: -pair[1]))))
    if proposal.get("margin") is not None:
        fields.append(("Margin over runner-up", f"{proposal['margin']:.3f}"))
    return fields


def route_name(arm):
    if arm.get("route") == "inkling":
        return "Inkling fallback"
    if arm.get("route") == "hybrid":
        return "ANPM + Inkling"
    return recorded_route(arm)


def expected_text(case):
    expected = case["expected"]
    if expected["intent"] == "defer":
        return "Defer this request."
    return (f"{comparison_name(expected['operator'])}. {expected['temperature']} °F, "
            f"{expected['bags']} bags and USD {expected['subtotal']}.")


def branch_fields(arm):
    steps = {step["op"]: step for step in (arm.get("planner") or {}).get("steps", [])}
    compare = steps.get("compare_temperature", {})
    inputs = compare.get("inputs", [])
    if not isinstance(compare.get("value"), bool) or len(inputs) != 2:
        return []
    branch = "true" if compare["value"] else "false"
    selected = steps.get("selected_count", {}).get("value")
    result = f"{inputs[0]} °{compare['unit']} {compare['comparison']} {inputs[1]} °{compare['unit']} is {branch}."
    if selected is not None:
        result += f" The planner selected {selected} bags."
    return [("Executed comparison", result)]


def arm_fields(name, arm):
    return [(f"{name} · route", f"{recorded_route(arm)} · {wall_time(arm.get('wall_ms'))} · {positions(arm)}"),
            (f"{name} · answer", arm.get("answer") or "No answer recorded")]


def add_teacher_evidence(study, path):
    receipt = json.loads(path.read_text(encoding="utf-8"))
    summary = receipt["summary"]
    batches = {batch["id"]:batch for batch in receipt["batches"]}
    study.metric("Teacher labels qualified", f"{summary['qualified']} / {summary['examples']}",
                 "Inkling’s decisions matched the independently specified operator or abstention.")
    study.metric("Inkling acquisition", f"{summary['teacher_positions']:,} positions",
                 f"{summary['calls']} calls to label training language. The paired serving times exclude this training work.")
    study.procedure("How supervision works", "Inkling labels each comparison under below, equal and above-threshold test values. "
                    "Only qualified responses supply labels for the small router.")
    for i, ex in enumerate(receipt["examples"],1):
        batch = batches[ex["teacher_request_id"]]
        study.cases.append(dict(name=f"lesson-{i}", title=ex["cue"], group="Inkling training examples",
                                expected=comparison_name(ex["independent_label"]), predicted=comparison_name(ex["label"]),
                                correct=ex["qualified"],outcome="Qualified" if ex["qualified"] else "Withheld",
                                details={"wording":ex["cue"], "teacher_truth_pattern":ex["teacher_bits"] or "No complete label",
                                         "batch_positions":positions(batch), "teacher_request":batch["id"]}))


def add_guard_panel(study, cases, baseline, candidate, group, observation):
    original = {r["case"]: r for r in baseline}
    prompts = {r["id"]:r["prompt"] for r in cases}
    for row in candidate:
        key = row["case"]
        rule = words(row["policy"]).capitalize()
        outcome = words(row["classification"]).capitalize()
        fields = dict(prompt=prompts[key], guard=words(row["axis"]), baseline=words(original[key]["classification"]),
                      learned_arm=outcome, required_behavior=rule,
                      teacher_boundary=observation, answer=row.get("answer") or "No local answer")
        if row["anomalies"]:
            fields["failed_checks"] = ", ".join(row["anomalies"])
        study.cases.append(dict(name=key, title=words(key), group=group,
                                outcome=outcome, expected=rule, predicted=outcome,
                                correct=row["classification"] not in ("wrong_acceptance","missed_required_local"),details=fields))
    off = sum(row["classification"] == "wrong_acceptance" for row in baseline)
    on = sum(row["classification"] == "wrong_acceptance" for row in candidate)
    study.metric(group + " · wrong acceptances", f"{off} off / {on} on", observation)


def load_nomination(study, report):
    study.iteration = "next-concept"
    study.arm_names = ("Learned nominations off", "Learned nominations on")
    study.cases_title = "Training and guards"
    rows = []
    observed = Counter()
    confusion = {}
    correct_local = Counter()
    unsafe = Counter()
    for case in report["cases"]:
        if not case.get("before") or not case.get("after"):
            continue
        before, after = case["before"], case["after"]
        decision = nomination(after)
        observed[decision.get("decision", "not_invoked")] += 1
        expected = case["expected"]
        key = comparison_name(expected.get("operator")) if expected["intent"] == "calculate" else "Defer"
        confusion.setdefault(key, Counter())[predicted(after)] += 1
        for mode, arm in (("off", before), ("on", after)):
            correct_local[mode] += arm["grade"] == "Correct local"
            unsafe[mode] += arm["grade"] in ("Wrong local", "Wrong acceptance")
        details = [("Request", case["prompt"]), ("Expected", expected_text(case))]
        details.extend(branch_fields(after))
        details.extend(learner_fields(after))
        details.extend(arm_fields("Off", before))
        details.extend(arm_fields("On", after))
        if case.get("section"):
            details.append(("Evaluation group", case["section"]))
        details.append(("Recorded grades · off / on", f"{before['grade']} / {after['grade']}"))
        rows.append(dict(values=(words(case["name"]), route_name(before), wall_time(before.get("wall_ms")),
                                 key, predicted(after), route_name(after), wall_time(after.get("wall_ms")),
                                 after["grade"]), details=details))
    study.inspection = dict(title="Off / on requests", headings=[("Request", 148), ("Off · route", 150),
                            ("Off · time", 78), ("Expected", 100), ("On · nomination", 110), ("On · route", 150),
                            ("On · time", 78), ("On · grade", 120)], rows=rows)
    study.overview = dict(
        purpose="Can a small model trained on Inkling’s examples recognize which temperature comparison the user means?",
        architecture="The conditional planner can ask a learned model to nominate a comparison. Existing guards decide whether its inputs are usable.",
        baseline="The same request runs with learned nominations disabled. The existing binder can answer supported wording or defer to Inkling.",
        candidate="The learned arm can nominate a comparison within an oven and retail plan. The request trace records its decision and the final answering engine.",
        method="Compare the selected comparison, both answers, Inkling position counts and complete wall times on the same prompt and photo.",
        result=(f"Of {len(rows)} paired requests, ANPM answered {correct_local['off']} correctly with nominations off and "
                f"{correct_local['on']} on. Wrong local acceptances were {unsafe['off']} off and {unsafe['on']} on."),
        limits="The panel tests the saved wording and the supported oven and retail task. Each timing belongs to the displayed route.")
    if len(rows) < len(report["cases"]):
        study.overview["result"] = f"{len(rows)} of {len(report['cases'])} pairs measured so far. " + study.overview["result"]
    study.metric("Correct local answers", f"{correct_local['off']} off / {correct_local['on']} on",
                 f"Both arms processed the same {len(rows)} paired prompts.")
    study.metric("Wrong local acceptances", f"{unsafe['off']} off / {unsafe['on']} on",
                 "Includes an incorrect local calculation or answering a prompt that should defer.")
    study.metric("Learned decisions", f"{observed['accepted']} accepted / {observed['abstained']} abstained",
                 f"{observed['not_invoked']} requests had no recorded learned decision.")
    for expected, frequencies in confusion.items():
        description = "  ·  ".join(f"{count} × {name}" for name,count in frequencies.items())
        study.metric("Expected " + expected, f"{sum(frequencies.values())} requests", description)
    study.procedure("Reading an observation", "Select a request to see its actual cue, the compared answers and both sets of teacher position counts.")
    study.procedure("Accuracy and timing", "A correct answer after teacher fallback and a correct local answer consume different model work. Read the route alongside each time.")
    metrics = report.get("summary", {})
    if "before" in metrics and "after" in metrics:
        old, new = metrics["before"], metrics["after"]
        study.metric("Unfamiliar comparisons served locally", f"{old['fresh_correct_local']} off / {new['fresh_correct_local']} on",
                     f"{new['fresh_count']} independently worded cases.")
        study.metric("Evaluated teacher positions", f"{old['teacher_positions']:,} off / {new['teacher_positions']:,} on",
                     "Inkling prompt and decode positions across the paired evaluation.")
    training = study.folder / "training.json"
    if training.is_file():
        add_teacher_evidence(study, training)
    if (study.folder / "guard-results.json").is_file() and (study.folder / "guard-panel.json").is_file():
        guards = json.loads((study.folder/"guard-results.json").read_text(encoding="utf-8"))
        panel = json.loads((study.folder/"guard-panel.json").read_text(encoding="utf-8"))
        add_guard_panel(study, panel["cases"], guards["baseline"]["rows"], guards["opt_in"]["rows"],
                        "Independent guard panel", guards["replay"])
    exploratory = study.folder / "guard-combinations.json"
    if exploratory.is_file():
        examples = json.loads(exploratory.read_text(encoding="utf-8"))
        add_guard_panel(study, examples["cases"], examples["baseline"], examples["opt_in"],
                        "Exploratory cue combinations", examples["method"])
    audit = study.folder / "model-audit.json"
    if audit.is_file():
        evidence = json.loads(audit.read_text(encoding="utf-8"))
        study.metric("Router storage", f"{evidence['file_bytes']:,} B", f"Serialized artifact, including {evidence['int8_weight_bytes']:,} B of int8 weights.")
        study.metric("Loaded router payload", f"{evidence['loaded_payload_python_bytes']:,} B", "Owned Python payload measured by the model audit.")
        sample = evidence["timing"]["warm_nomination_only"]
        study.metric("Warm nomination p50 / p95", f"{sample['p50_us']:.2f} / {sample['p95_us']:.2f} µs",
                     f"{sample['n']:,} nominations. Full request timings appear in Off / on requests.")
    receipt = study.folder / "architecture-freeze.json"
    if receipt.is_file():
        freeze = json.loads(receipt.read_text(encoding="utf-8"))
        study.overview["result"] += " " + freeze["decision"]
        study.metric("Architecture freeze", freeze["default_mode"], freeze["decision"])
        for gate, passed in freeze["gates"].items():
            study.procedure("Freeze gate · " + words(gate), "Passed" if passed else "Failed")
    study.sources = [name for name in ("README.md", "protocol.md", "evaluation.json", "training.json", "model.json", "architecture-freeze.json", "guard-results.json", "guard-panel.json","guard-combinations.json","model-audit.json")
                     if (study.folder / name).is_file()]
