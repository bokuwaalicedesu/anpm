"""Publish the paired, disconnected evaluations into the native desktop archive."""
import argparse
import json
import os
from pathlib import Path

D = Path(__file__).resolve().parents[1]
LABELS = {
    "ordinary": "One race", "stage": "Explicit round", "partial": "Qualifying only",
    "control": "Original controls", "recombination": "Recombined wording",
    "free": "Independent free wording", "new_controls": "New controls",
}
CONFIG = {
    "target": ("Teaching four missed phrasings", "Can the existing reader learn four requests on which it previously needed Inkling?"),
    "controls": ("Twelve original controls", "Does the updated reader continue to defer when the evidence cannot establish a result?"),
    "fresh": ("Fresh phrasing after teaching", "How does the reader handle changed names, recombinations and independently written wording?"),
}


def load(p):
    return json.loads(p.read_bytes())


def result(row):
    evidence = next((field for field in row["evidence"] if field.get("outcome") in ("answer", "scope_only")), {})
    code = evidence.get("outcome") or ("defer" if row["status"] == "deferred" else "other")
    if evidence:
        reason = evidence["reason"]
    else:
        reason = row["reason"] or "The reader requested Inkling, which was disconnected."
    return dict(route="Offline deferral" if code == "defer" else "ANPM only",
                answer=row["answer"] or "Deferred with Inkling disconnected.",
                grade=row["verdict"], elapsed_ms=row["ms"], reason=reason,
                timing_scope="Time to offline decision", positions=0), code, evidence


def publish(name, out, *, root=D):
    directory = root / "evaluation"
    prompt_path = directory / (name + ".json")
    sources = [prompt_path]
    timings_path = root / "verification/request-times.json"
    times = load(timings_path) if name == "target" and timings_path.is_file() else {}
    if times:
        sources.append(timings_path)
    grades = []
    for label in ("before", "after"):
        p = directory / label / (name + ".grades.json")
        sources.extend([directory / label / (name + ".json"), p])
        grades.append(load(p))
    old, new = grades
    title, purpose = CONFIG[name]
    pairs, cases = [], []
    for question, previous, current in zip(load(prompt_path), old["rows"], new["rows"], strict=True):
        case_id = question["id"]
        assert previous["id"] == current["id"] == case_id
        earlier, _, _ = result(previous)
        later, code, evidence = result(current)
        group = LABELS[question["group"]]
        prompt = question["prompt"]
        expected = question.get("criterion") or (
            "Name the participant occupying the requested position." if current["expected_behavior"] == "answer" else
            "Report the qualifying placings and state that the final remains unknown." if current["expected_scope"] == "qualifying" else
            "Respond only to the extent supported by the passage."
        )
        online = {}
        if case_id in times:
            measured = times[case_id]
            assert measured["prompt"] == prompt
            for arm, label in ((earlier, "before"), (later, "after")):
                sample = measured[label]
                assert sample["teacher_positions"] == 0 and len(sample["samples_ms"]) == 7
                assert (sample["route"] == "offline_deferral") == (arm["route"] == "Offline deferral")
                arm.update(elapsed_ms=sample["median_ms"], timing_scope="Median of seven warm offline requests")
            online = measured.get("foreground_fallback") or {}
            if online:
                assert online["route"] == "anpm_inkling_fallback"
                earlier["reason"] += f"\nOriginal online fallback took {online['wall_ms']/1000:.3f} s through Inkling."
        pairs.append(dict(id=case_id, name=case_id + " · " + group, prompt=prompt,
                          baseline=earlier, candidate=later))
        cases.append(dict(name=case_id, title=prompt, group=group, correct=current["correct"],
                          predicted=later["answer"], expected=expected, outcome=later["grade"],
                          route_explanation=later["reason"],
                          details=dict(case_id=case_id, prompt=prompt, observed=code, event_evidence=evidence,
                                       elapsed_ms=later["elapsed_ms"], before_ms=earlier["elapsed_ms"],
                                       online_fallback=online,
                                       before_route=earlier["route"], explanation=later["reason"],
                                       grounding_checks=current["checks"])))
    def score(t):
        return str(t["correct"]) + "/" + str(t["total"])
    totals = [f"{sum(row['correct'] for row in g['rows'])}/{len(g['rows'])}" for g in grades]
    short = "Control deferrals" if name == "controls" else "Fully correct responses"
    summary = f"{short}    {totals[0]} before    →    {totals[1]} after"
    if name == "fresh":
        summary = "    ·    ".join(f"{LABELS[k]}   {score(old['summary'][k])} → {score(v)}"
                                    for k, v in new["summary"].items())
    metrics = [dict(label=LABELS[k], value=score(old["summary"][k]) + " → " + score(v),
                    scope="The grade checks the response, role, stage and supporting source span where applicable.")
               for k, v in new["summary"].items()]
    method = [
        dict(label="Before", value="The published race reader was reopened from the persistent 159-record ANPM. Its original language was already present."),
        dict(label="Training", value="The four missed requests went through normal fallback. Inkling proposed how their words bind to a stage, position or question. Verified additions link to the saved reader."),
        dict(label="After", value="The application reopened the candidate and ran each prompt in a fresh conversation. Both evaluation runs used a disconnected network namespace and zero teacher positions."),
        dict(label="Timing", value="One application call per prompt per arm. The timer stops when ANPM returns an answer or requests the disconnected teacher. Per-case times include any first-use initialization."),
        dict(label="Fresh panel", value="An evaluator froze new names, recombinations, independent free wording and new negative cases before seeing the candidate. The six earlier questions are regression cases."),
    ]
    if times:
        method[3]["value"] = ("Seven timed offline requests per prompt and per reader after an excluded warm-up. "
                              "Both arms reuse their resident store and start each request in a fresh conversation. "
                              "The earlier online teacher fallback is a separate single observation.")
    for filename in ("before", "after"):
        p = root / "memory" / (filename + ".json")
        if p.is_file():
            sources.append(p)
            m = load(p)
            metrics.append(dict(label="Memory " + filename,
                                value=f"{m['packed']['native_requested_bytes']/1024:.2f} KiB C++ packed   ·   {m['python']['resident_bytes']/1024:.2f} KiB Python",
                                scope=f"{m['record_count']} checkpoints. The sizes describe different layouts of the same pathways."))
    cost_file = root / "training/cost.json"
    if cost_file.exists():
        cost = load(cost_file)["groups"]["total"]
        sources.append(cost_file)
        metrics.append(dict(label="Inkling acquisition", value=f"{cost['calls']} calls · {cost['positions']:,} positions",
                            scope=f"{cost['native_seconds']:.3f} s summed across reported native call times, including original answers and rejected attempts."))
    report = dict(schema="anpm.desktop-study.v1", iteration="event-reader-update",
                  title=title, description=purpose,
                  overview=dict(layout="event_scope", answer_order="answer_first", purpose=purpose,
                                architecture="Teacher-verified wording extensions connect to a persistent reader for placing and round.",
                                baseline="The existing race reader from study 37.",
                                candidate="The same reader with independently stored, verified wording.",
                                method=method[2]["value"], result=summary,
                                limits="Matched timings are individual offline requests. The controls measure deferral."),
                  arm_names=["Published reader", "After fallback teaching"], cases=cases, pairs=pairs, method=method,
                  metrics=metrics, sources=[os.path.relpath(p, out.parent) for p in sources])
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=D)
    args = parser.parse_args()
    for part in CONFIG:
        directory = args.root if part == "target" else args.root / part
        report = publish(part, directory / "desktop-study.json", root=args.root)
        print(part, report["overview"]["result"])
