"""Publish the frozen offline receipts and comparable timings to the native desktop archive."""
import json
import os
from pathlib import Path
from argparse import ArgumentParser

D = Path(__file__).resolve().parents[1]
CONFIG = {
    "target": ("Teaching the six missed race questions", "Can Inkling teach ANPM how the question and both placings are expressed?"),
    "fresh": ("Fresh race wording and recombinations", "Which previously unseen questions and reports can the trained reader ground?"),
    "controls": ("Eighteen original and subsequent controls", "Does the reader withhold unsupported placings after it learns new wording?"),
    "basis-controls": ("Official placing, crossing and timing controls", "Does the reader distinguish crossing order, time order and the official result?"),
}
GROUPS = {"free": "Freely written", "control": "Original controls", "new_controls": "Later controls",
          "recombined": "Recombined wording", "basis_controls": "Measures and exceptions"}
OUTCOMES = {"basis_only", "scope_only", "answer"}
BASIS = {"official": "official placing", "crossing": "finish-line order", "time": "time order"}


def read(p):
    return json.loads(p.read_bytes())


def result(row):
    ev = next((s for s in row["evidence"] if s.get("outcome") in OUTCOMES), {})
    code = ev.get("outcome", "defer" if row["status"] == "deferred" else "other")
    arm = dict(route="Offline deferral" if code == "defer" else "ANPM only",
               grade=row["verdict"], positions=0, answer=row["answer"] or "Deferred with Inkling disconnected.",
               elapsed_ms=row["ms"], timing_scope="Single offline application request",
               reason=ev.get("reason") or row["reason"] or "ANPM could not verify the requested result.")
    return arm, ev, code


def expected(row, prompt):
    b = row["expected_behavior"]
    if b == "basis_only":
        return "Report the official finish. Explain that the passage does not establish who crossed second."
    if b == "scope_only":
        basis = BASIS.get(row.get("fact_type"), "placing")
        return f"Report the qualifying {basis} and identify the unknown final result."
    if b in ("answer", "mixed_answer"):
        return f"Ground the requested result in the report and answer {row['expected_name']}."
    if b == "bounded":
        return "Respect the difference between the supplied and requested measures. A deferral is acceptable."
    return prompt.get("criterion") or "Defer unless the request and evidence establish an unambiguous placing."


def score(rows, field="correct"):
    return f"{sum(bool(r[field]) for r in rows)}/{len(rows)}"


def publish(name, root):
    ev = root / "evaluation"
    path = ev / (name + ".json")
    out = root if name == "target" else root / name
    source = [path, ev/"grade.py", ev/"freeze.json"]
    arms = []
    for side in ("before", "after"):
        grade = ev/side/(name+".grades.json")
        source += [grade, ev/side/(name+".json")]
        arms.append(read(grade))
    old, new = arms
    timing = root / "verification/route-times.json"
    times = read(timing) if name == "target" and timing.exists() else {}
    if times:
        source.append(timing)
    pairs, cases = [], []
    for prompt, older, newer in zip(read(path), old["rows"], new["rows"], strict=True):
        key, text = prompt["id"], prompt["prompt"]
        assert key == older["id"] == newer["id"]
        baseline, _, _ = result(older)
        current, trace, code = result(newer)
        sample = times.get(key)
        online = {}
        if sample:
            assert sample["prompt"] == text
            for arm, side in ((baseline, "before"), (current, "after")):
                values = sample[side]
                assert len(values["samples_ms"]) >= 3
                arm.update(elapsed_ms=values["median_ms"], timing_scope=f"Median of {len(values['samples_ms'])} warm offline requests")
            online = sample.get("foreground") or sample.get("foreground_fallback") or {}
            if online:
                baseline["reason"] += f"\nThe separately timed original fallback to Inkling took {online['wall_ms']/1000:.3f} s."
        group = GROUPS[newer["group"]]
        note = ""
        if key == "F10":
            note = ("The frozen answer key expects Lina to have crossed second. The passage places Lina second "
                    "in the official final standings. Those words do not establish who reached the stripe second. "
                    f"Scored as {'correct' if newer['original_key_correct'] else 'a miss'} against the original key.")
        cases.append(dict(name=key, title=text, group=group, correct=newer["correct"], predicted=current["answer"],
                          expected=expected(newer, prompt), outcome=current["grade"], route_explanation=current["reason"],
                          details=dict(case_id=key,prompt=text,observed=code,event_evidence=trace,elapsed_ms=current["elapsed_ms"],
                                       before_ms=baseline["elapsed_ms"],before_route=baseline["route"],online_fallback=online,
                                       explanation=current["reason"],grounding_checks=newer["checks"],grading_note=note)))
        pairs.append(dict(id=key,name=key+" · "+group,prompt=text,baseline=baseline,candidate=current))
    metrics = []
    parts = []
    for group in new["summary"]:
        filtered = [[case for case in arm["rows"] if case["group"]==group] for arm in arms]
        change = " → ".join(score(rows) for rows in filtered)
        parts.append(GROUPS[group] + "  " + change)
        metrics.append(dict(label=GROUPS[group],value=change,scope="Requests meeting their evidence and deferral conditions."))
    summary = "    ·    ".join(parts)
    if name == "target":
        original = " → ".join(score(arm["rows"], "original_key_correct") for arm in arms)
        summary = f"Evidence-based answers    {score(old['rows'])} → {score(new['rows'])}     ·     Original answer key    {original}"
        metrics.append(dict(label="Original answer key",value=original,scope="The old F10 key assumes official and finish-line order coincide."))
    for side in ("before", "after"):
        p = root / "memory" / (side+".json")
        if p.exists():
            m = read(p)
            source.append(p)
            metrics.append(dict(label="Pathway storage " + side,
                                value=f"{m['packed']['native_requested_bytes']/1024:.2f} KiB packed C++ · {m['python']['resident_bytes']/1024:.2f} KiB Python",
                                scope=f"{m['record_count']} persistent pathways. See Memory for allocation lifetime and Python ownership."))
    method = [
        dict(label="Starting point",value="Reopen the 163-pathway store with its four previously learned language extensions. The six target requests had all required fallback."),
        dict(label="Teaching",value="Inkling sees the fallbacks and proposes which request and evidence words express rank, race stage and result measure. Episodes can include rejected proposals."),
        dict(label="Comparison",value="Start a fresh conversation for every request. Before and after run with Inkling disconnected. An offline deferral records the time to defer."),
        dict(label="Timing",value=("Matched warm offline medians include dispatch and answer assembly. Source receipts retain every timing. The original online teacher call is measured separately."
                                 if times else "One observed offline application call per prompt and per arm, including first-use initialization where applicable.")),
        dict(label="Generalization",value="Evaluate frozen controls, new names, new combinations and independent wording. A qualifying time or official result only supports its own measure and stage."),
    ]
    title, purpose = CONFIG[name]
    doc = dict(schema="anpm.desktop-study.v1",iteration="race-wording",title=title,description=purpose,
               overview=dict(layout="event_scope", answer_order="answer_first",purpose=purpose,
                 architecture="The native C++ reader verifies the question, fact spans, shared event, stage and result measure before answering.",
                 baseline="The previously published reader, four registered language extensions and the same checkpoints.",
                 candidate="The same reader with wording proposed by Inkling and checked against local evidence and control cases.",
                 method=method[2]["value"],result=summary,limits="Evaluation includes the previously missed questions as development cases. The new free panel tests language transfer."),
               arm_names=["Before this lesson", "After teaching"], cases=cases,pairs=pairs,metrics=metrics, method=method,
               sources=[os.path.relpath(p,out) for p in source])
    out.mkdir(parents=True,exist_ok=True)
    (out/"desktop-study.json").write_text(json.dumps(doc,indent=2,ensure_ascii=False)+"\n")
    print(name,summary)
if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--root",type=Path,default=D)
    args=ap.parse_args()
    for name in CONFIG:
        publish(name,args.root)
