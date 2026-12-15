"""Publish scored cases and timing receipts for the native desktop."""

import argparse
import json
from pathlib import Path

D = Path(__file__).resolve().parent.parent

GROUPS = {
    "seed": "Original lesson",
    "ordinary": "Race placings",
    "stage": "Explicit stage",
    "partial": "Qualifying evidence only",
    "multiple": "Two stages",
    "control": "Boundary",
}
BEHAVIOR = {
    "qualified_only": "Identify the qualifying result and explain that the final is unknown.",
    "protect_final": "Withhold the final result.",
    "defer": "Defer to the teacher.",
}


def load(relative):
    return json.loads((D / relative).read_bytes())


def observed(row):
    evidence = row["evidence"]
    if row["status"] == "deferred":
        return "defer", {}
    if len(evidence) == 1 and evidence[0].get("outcome") in ("answer", "scope_only"):
        return evidence[0]["outcome"], evidence[0]
    return "other", {}


def arm(row):
    outcome, evidence = observed(row)
    scopes = {"event": "race", "qualifying": "qualifying", "final": "final"}
    if outcome == "defer":
        reason = (
            row["reason"]
            or "The disconnected reader needed another source of evidence."
        )
    elif outcome == "other":
        reason = "The local response has a different execution trace."
    else:
        a = scopes.get(evidence.get("requested_scope"), "unspecified")
        b = scopes.get(evidence.get("observed_scope"), "unspecified")
        rank = {1: "first place", 2: "second place"}.get(
            evidence.get("requested_rank"), "unspecified rank"
        )
        reason = f"Requested · {rank}, {a}\nEstablished stage · {b}."
        if outcome == "scope_only":
            reason += " The final result remains unknown."
    result = dict(
        route="Offline deferral" if outcome == "defer" else "ANPM only",
        elapsed_ms=row["ms"],
        positions=0,
        grade=row["verdict"],
        answer=(row["answer"] or "Inkling disconnected.")
        if outcome != "defer"
        else "Deferred with Inkling disconnected.",
        reason=reason,
        timing_scope="Time to offline decision",
    )
    return result, outcome, evidence


def report(before_name, after_name, output, reserve=False):
    base = "evaluation/reserve/" if reserve else "evaluation/"
    earlier = load(base + before_name + ".grades.json")
    later = load(base + after_name + ".grades.json")
    panel = load(base + "panel.json")
    diagnostic_path = base + after_name + ".reasons.json"
    diagnostic = {}
    if (D / diagnostic_path).is_file():
        diagnostic = {r["id"]: r["reason"] for r in load(diagnostic_path)["rows"]}
    audit_path = base + after_name + ".audit.json"
    audit = {}
    if (D / audit_path).is_file():
        audit = {r["id"]: r["observation"] for r in load(audit_path)["rows"]}
    audited = {
        "explicit_winner_other_stage_unbound": (
            "Correct winner · partial binding",
            "The stated winner is correct. The reader left another placing without its full stage binding.",
        ),
        "only_explicit_qualifying_runner_up": (
            "Partial qualifying report",
            "The reader correctly reported the qualifying runner-up and left the final unresolved. It missed the stated qualifying winner.",
        ),
    }
    rows = []
    pairs = []
    for a, b, c in zip(earlier["rows"], later["rows"], panel, strict=True):
        assert a["id"] == b["id"] == c["id"]
        baseline, _, _ = arm(a)
        candidate, outcome, evidence = arm(b)
        audit_grade, audit_note = audited.get(audit.get(c["id"]), (b["verdict"], ""))
        candidate["grade"] = audit_grade
        if audit_note:
            candidate["reason"] += "\n" + audit_note
        if outcome == "defer" and c["id"] in diagnostic:
            reason = diagnostic[c["id"]]
            candidate["reason"] = {
                "Question wording": "The recorded reader could bind the placings but did not recognize the requested result.",
                "Question and evidence wording": "The reader could not fully bind the question or all the reported placings.",
                "Evidence wording": "The reader recognized the question but could not establish the placings from the passage.",
            }.get(reason, reason)
        expected = c.get("criterion") or (
            "Identify "
            + str(c["name"])
            + " for the requested "
            + str(c["scope"])
            + " result."
            if c.get("behavior") == "answer"
            else BEHAVIOR.get(c.get("behavior"), "Withhold any unsupported result.")
        )
        title = GROUPS.get(c["group"], c["group"])
        details = dict(
            case_id=c["id"],
            prompt=c["prompt"],
            observed=outcome,
            event_evidence=evidence,
            elapsed_ms=b["ms"],
            before_ms=a["ms"],
            before_route=baseline["route"],
            explanation=candidate["reason"],
            grounding_checks=b["checks"],
        )
        rows.append(
            dict(
                name=c["id"],
                title=c["prompt"],
                group=title,
                predicted=candidate["answer"],
                expected=expected,
                correct=b["correct"],
                outcome=audit_grade,
                route_explanation=candidate["reason"],
                details=details,
            )
        )
        pairs.append(
            dict(
                id=c["id"],
                name=c["id"] + " · " + title,
                prompt=c["prompt"],
                baseline=baseline,
                candidate=candidate,
            )
        )
    summary = later["summary"]

    def counts(side, names):
        selected = [side[k] for k in names if k in side]
        return (
            f"{sum(x['correct'] for x in selected)}/{sum(x['total'] for x in selected)}"
        )

    def metric(label, value, scope):
        return dict(label=label, value=str(value), scope=scope)

    metrics = [
        metric(
            GROUPS[k],
            counts(earlier["summary"], [k]) + " → " + counts(summary, [k]),
            "Responses graded against the required scope and original name positions.",
        )
        for k in GROUPS
        if k in summary and summary[k]["total"]
    ]
    if after_name == "final" and (D / "training/cost.json").is_file():
        cost = load("training/cost.json")["summary"]
        metrics.extend(
            [
                metric(
                    "Inkling teaching calls",
                    cost["calls"],
                    "Unique request IDs across foreground work and the teaching worker.",
                ),
                metric(
                    "Teacher positions",
                    f"{cost['positions']:,}",
                    f"{cost['prompt']:,} prompt and {cost['decode']:,} decode positions. Includes rejected teaching attempts.",
                ),
                metric(
                    "Total model call time",
                    f"{cost['sum_seconds']:,.1f} s",
                    "Sum of recorded call durations. Concurrent and foreground work can overlap.",
                ),
            ]
        )
    score = counts(summary, ["ordinary", "stage"])
    limited = counts(summary, ["partial"])
    multiple = counts(summary, ["multiple"])
    protected = counts(summary, ["control"])
    result = (
        f"Full evidence checks   ·   {score} direct    {limited} qualifying-only    "
        f"{multiple} two-stage    {protected} controls"
    )
    if reserve:
        result = f"Second panel  ·  Full checks    {score} direct    {limited} qualifying-only    {protected} controls"
    method = [
        dict(
            label="Training",
            value="Inkling answered the original question. The teaching worker checked new names, positions and stages before publishing the two connected procedures.",
        ),
        dict(
            label="First evaluation",
            value="A separate evaluator froze the wording and correct results before opening the candidate. Each case ran through the application with Inkling disconnected.",
        ),
        dict(
            label="Result checks",
            value="Each local name needs a matching source range, placing and stage. A qualifying-only response must identify the qualifying placing and acknowledge that the final result is unknown.",
        ),
        dict(
            label="Offline timing",
            value="Elapsed wall time ends when the local application answers or requests help. Both offline arms used zero Inkling positions.",
        ),
    ]
    if (D / "training/source.json").is_file():
        source = load("training/source.json")["request"]
        method.insert(
            1,
            dict(
                label="Original teacher example",
                value=source["prompt"]
                + "\nInkling answered “"
                + source["answer"]
                + "”",
            ),
        )
    if (D / "training/worker.json").is_file():
        attempt = load("training/worker.json")["feedback"]
        method.insert(
            2,
            dict(
                label="First teaching decision",
                value=attempt["decision"].capitalize() + ". " + attempt["reason"],
            ),
        )
    if (D / "training/refined.json").is_file():
        latest = load("training/refined.json")["decision"]
        method.insert(
            3,
            dict(
                label="Reviewed lesson",
                value=latest["decision"].capitalize() + ". " + latest["reason"],
            ),
        )
    if after_name == "final" and (D / "training/nomination.json").is_file():
        nomination = load("training/nomination.json")
        sizes = nomination["sizes"]
        method.append(
            dict(
                label="Language in the nominated reader",
                value=f"Inkling’s checked examples supplied {sizes['pred']} placing phrases, {sizes['q']} question forms and {sizes['scopes']} stage markers. {sizes['joins']} question forms can take an independently validated stage.",
            )
        )
    if audit:
        accurate_names = sum(
            r["group"] in ("ordinary", "stage")
            and (
                r["correct"]
                or audit.get(r["id"]) == "explicit_winner_other_stage_unbound"
            )
            for r in later["rows"]
        )
        total_direct = sum(r["group"] in ("ordinary", "stage") for r in later["rows"])
        metrics.append(
            metric(
                "Correct names on direct questions",
                f"{accurate_names}/{total_direct}",
                "Includes correct names whose supporting trace bound only part of the stage evidence.",
            )
        )
    study_title = "Race results · Evidence by stage"
    if reserve:
        study_title = "Race results · Independent second panel"
    elif after_name == "first":
        study_title = "Race results · First candidate"
    if (
        after_name == "final"
        and not reserve
        and (D / "evaluation/first.grades.json").is_file()
    ):
        method[0:0] = [
            dict(
                label="Comparison history",
                value="The first candidate was evaluated on these prompts before the follow-up stage check. See “Race results · First candidate” for its original responses and the separately frozen second panel for fresh wording.",
            )
        ]
    study = dict(
        schema="anpm.desktop-study.v1",
        iteration="event-scope",
        title=study_title,
        description="Select a request to inspect the two placings, the stage they establish and the response ANPM returned.",
        overview=dict(
            layout="event_scope",
            purpose="Which result does the evidence establish?",
            architecture="A learned reader binds people, positions and stage. The resolver checks which result follows.",
            baseline="Persistent ANPM before the connected lesson.",
            candidate="Persistent pathways evaluated with Inkling disconnected.",
            method=next(m["value"] for m in method if m["label"] == "First evaluation"),
            result=result,
            limits="This independently worded panel was kept separate from the first evaluation."
            if reserve
            else "The original teaching prompt is scored separately.",
        ),
        arm_names=["Before teaching", "After teaching"],
        method=method,
        metrics=metrics,
        pairs=pairs,
        cases=rows,
        sources=[
            base + "panel.json",
            base + before_name + ".json",
            base + after_name + ".json",
            base + after_name + ".grades.json",
            diagnostic_path,
            audit_path,
            "training/source.json",
            "training/worker.json",
            "training/refined.json",
            "training/nomination.json",
            "training/cost.json",
            "desktop/publish.py",
        ],
    )
    if after_name != "final":
        study["sources"] = [
            p
            for p in study["sources"]
            if p not in ("training/nomination.json", "training/cost.json")
        ]
    study["sources"] = [p for p in study["sources"] if (D / p).is_file()]
    from os.path import relpath

    study["sources"] = [
        relpath(D / source, output.parent) for source in study["sources"]
    ]
    output.write_text(json.dumps(study, indent=2, ensure_ascii=False) + "\n")
    return study


def matched():
    folder = D / "matched"
    if not (folder / "offline").is_dir():
        return
    titles = {
        "original": "Original prompt",
        "different_wording": "Swapped roles",
        "qualifying_only": "Qualifying evidence only",
        "explicit_final": "Final placings",
        "changed_outcome": "Conflicting evidence",
    }
    pairs, sources = [], ["measure.py", "cases.json"]

    def measured(path, kind):
        raw = json.loads(path.read_bytes())
        samples = raw["samples"][1:]
        item = samples[-1]
        if kind == "offline":
            local = item["variant"] == "event_scope"
            label = "ANPM only" if local else "Offline deferral"
            if local:
                detail = item.get("binding") or {}
                reason = (
                    "The learned reader and resolver recorded "
                    + str(detail.get("outcome", "a grounded response")).replace(
                        "_", " "
                    )
                    + "."
                )
            else:
                reason = item["reason"]
        else:
            label = "Inkling only" if kind == "bypass" else "ANPM → Inkling fallback"
            reason = (
                "ANPM bypassed."
                if kind == "bypass"
                else "The request reached Inkling after ANPM deferred."
            )
        timing = (
            "Median of five measured requests"
            if kind == "offline"
            else "Second warm request"
        ) + " after one warm-up."
        return dict(
            route=label,
            elapsed_ms=raw["median_ms"],
            positions=item["prompt"] + item["decode"],
            answer=item["answer"] or "Deferred with Inkling disconnected.",
            reason=reason,
            grade="Measured",
            timing_scope=timing,
        ), raw["prompt"]

    for case, prompt in load("matched/cases.json").items():
        paths = {
            kind: folder / kind / (case + ".json")
            for kind in ("offline", "bypass", "fallback")
        }
        if not paths["offline"].is_file() or not paths["bypass"].is_file():
            return
        online, a = measured(paths["bypass"], "bypass")
        offline, b = measured(paths["offline"], "offline")
        assert a == b == prompt
        pairs.append(
            dict(
                id=case,
                name=titles.get(case, case),
                prompt=prompt,
                baseline=online,
                candidate=offline,
            )
        )
        sources.extend(str(paths[k].relative_to(folder)) for k in ("bypass", "offline"))
        if offline["route"] == "Offline deferral":
            if not paths["fallback"].is_file():
                return
            fallback, c = measured(paths["fallback"], "fallback")
            assert c == prompt
            pairs.append(
                dict(
                    id=case + "-fallback",
                    name=titles.get(case, case) + " · online",
                    prompt=prompt,
                    baseline=online,
                    candidate=fallback,
                )
            )
            sources.append(str(paths["fallback"].relative_to(folder)))
    study = dict(
        schema="anpm.desktop-study.v1",
        iteration="event-scope",
        title="Race results · Inkling and ANPM timings",
        description="Compare Inkling alone, local decisions with Inkling disconnected and actual online fallback on the same prompt.",
        overview=dict(
            purpose="What does each route cost for the same race question?",
            architecture="The same learned reader and scope resolver serve offline and online requests.",
            baseline="Inkling alone with ANPM bypassed.",
            candidate="ANPM alone, plus a separate online fallback where a decision needed Inkling.",
            method="One uncounted warm-up for each prompt and mode. Local timings are medians of five runs. Each Inkling timing is one measured warm call.",
            result=f"{len(pairs)} matched comparisons. Select Paired timings for the exact responses and model positions.",
            limits="Small timing sample with a warm local model.",
        ),
        arm_names=["Inkling alone", "ANPM route"],
        method=[
            dict(
                label="Scope",
                value="Whole-request elapsed wall time through the application. The timer includes route selection, model generation if needed and response construction.",
            )
        ],
        metrics=[],
        pairs=pairs,
        cases=[],
        sources=sources,
    )
    (folder / "desktop-study.json").write_text(
        json.dumps(study, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", default="baseline")
    parser.add_argument("--after", default="final")
    parser.add_argument("--out", type=Path, default=D / "desktop-study.json")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    report(args.before, args.after, args.out)
    if args.after != "first" and (D / "evaluation/first.grades.json").is_file():
        folder = D / "evaluation/first-review"
        folder.mkdir(exist_ok=True)
        report("baseline", "first", folder / "desktop-study.json")
    if (D / "evaluation/reserve/final.grades.json").is_file():
        report(
            "baseline",
            "final",
            D / "evaluation/reserve/desktop-study.json",
            reserve=True,
        )
    matched()
