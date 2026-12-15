"""Rebuild the desktop study from the archived native requests and qualification results."""
import argparse
import json
from pathlib import Path

from inkling import save_report


def read(path):
    return json.loads(path.read_bytes())


def build(folder):
    lesson = read(folder / "gsm8k-lesson.json")
    controls = {r["prompt"]: r for r in read(folder / "gsm8k-controls.json")["rows"]}
    grades = read(folder / "source-answer-grades.json")["results"]
    cases, pairs, sources = [], [], ["README.md", "source-method.md", "source-answer-grades.json", "gsm8k-lesson.json",
                                    "gsm8k-controls.json", "gsm8k-restart.json", "gsm8k-study.md", "gsm8k-binder-audit.json",
                                    "observation-memory.json"]
    marked = sum(g["outcome"] in ("passed", "failed") for g in grades)
    passed = sum(g["outcome"] == "passed" for g in grades)
    total_positions = 0
    for grade in grades:
        path = "observations/" + grade["id"] + ".json"
        obs = read(folder / path)
        positions = obs["prompt_rows"] + obs["decode_rows"]
        total_positions += positions
        sources.append(path)
        outcome = grade["outcome"]
        cases.append(dict(name=grade["id"], group="SmolTalk · Inkling-only exposure",
                          expected="Frozen independent rubric" if outcome != "ungraded" else "Conversation control",
                          predicted=obs["answer"], correct=None if outcome == "ungraded" else outcome == "passed",
                          outcome=outcome.title(), details=dict(prompt=obs["prompt"], answer=obs["answer"],
                          request_ms=obs["elapsed_ms"], inkling_positions=positions, grading=grade)))
    examples = lesson["holdouts"]
    for idx, graph in enumerate(examples):
        prompt = graph["prompt"]
        case_id = "transfer-" + str(idx + 1)
        if graph["route"] == "would_fall_back":
            cases.append(dict(name=case_id, group="Ambiguity check", expected="Defer", predicted="Defer",
                              correct=graph["passed"], outcome="Binding declined", details=dict(prompt=prompt,
                              reason="Only the decision was tested. This prompt had no timed model call.")))
            continue
        direct = controls[prompt]
        passed_both = direct["passed"] and graph["passed"]
        cases.append(dict(name=case_id, group="Fresh transfer · same question in both arms",
                          expected=graph["expected"] + " " + graph["unit"], predicted=graph["answer"],
                          correct=passed_both, outcome="Both passed" if passed_both else "Inspect arms",
                          details=dict(prompt=prompt, first_answer=direct["answer"], second_answer=graph["answer"],
                                       binding=graph["binding"], node_trace=graph["node_trace"])))
        pairs.append(dict(id=case_id, name=prompt, prompt=prompt,
                          baseline=dict(route_kind="inkling_only", elapsed_ms=direct["wall_ms"], positions=direct["positions"],
                                        grade="Pass" if direct["passed"] else "Fail", reason="Explicit Inkling-only control."),
                          candidate=dict(route_kind="anpm_only", elapsed_ms=graph["wall_ms"], positions=graph["positions"],
                                         grade="Pass" if graph["passed"] else "Fail",
                                         reason="The router bound a new base and rate to the admitted remaining-quantity graph.")))
    before, after = lesson["before"], lesson["after"]
    metrics = [
        ("Teacher answers passing independent checks", f"{passed}/{marked}", "SmolTalk math and code. Two greetings have no reference answer."),
        ("Inkling positions", f"{total_positions:,}", f"{len(grades)} SmolTalk requests. Includes prompt and generation."),
        ("Persisted pathways", f"{before['resident_records']} → {after['resident_records']}", "The separate, supervised GSM8K training example."),
        ("Retained graph-store RAM", f"{before['resident_bytes']:,} → {after['resident_bytes']:,} B", "Includes record metadata and indices."),
        ("Inkling positions on the two new questions", f"{sum(r['positions'] for r in controls.values())} → {sum(p['candidate']['positions'] for p in pairs)}",
         "Direct Inkling compared with the persisted ANPM graph on the same text.")
    ]
    audit = read(folder / "gsm8k-binder-audit.json")
    metrics.append(("Published questions bound without annotations", f"{audit['naturally_bound']}/{audit['rows_scanned']:,}",
                    "First 1,000 GSM8K training rows. Only a subset asks a compatible percentage question."))
    exposure = folder / "expert-exposure/summary.json"
    if exposure.is_file():
        stats = read(exposure)["totals"]["both"]["physical"]
        metrics.append(("Physical layer and expert pairs reached", f"{stats['observed']:,}/{stats['possible']:,}",
                        "Second, instrumented pass over the original six inputs and consumed output tokens."))
        sources.extend([str(exposure.relative_to(folder)), "expert-exposure/README.md"])
    overview = dict(purpose="Can public examples exercise frozen Inkling and teach the same growing ANPM a transferable operation?",
                    architecture="The public source supplies the question. Inkling produces the equation. The existing percentage compiler validates it and stores the graph in ANPM.",
                    baseline="Inkling alone answers each of two fresh questions with the desktop serving policy and prompt reuse disabled.",
                    candidate="The desktop client binds the new numbers and evaluates the qualified remaining-quantity graph in RAM.",
                    method="Six SmolTalk inputs measure teacher exposure. A separately selected GSM8K question trains the graph. Fresh transfer timings measure one full client request per arm per question with history disabled.",
                    result=f"{sum(p['candidate']['grade'] == 'Pass' for p in pairs)} of {len(pairs)} new numerical answers passed through ANPM. The ambiguous prompt was deferred at the binder.",
                    limits="The teaching question required human slot labels. The compiler already supported percentage graphs. The research records visible equations and expert selections. Graph admission verifies the visible computation. Timing has one observation per arm.")
    return dict(schema="anpm.desktop-study.v1", title="Learning from other projects’ public prompts",
                iteration="continual", description=overview["purpose"], overview=overview,
                arm_names=["Inkling only", "ANPM only"], pairs=pairs, cases=cases, sources=sources,
                metrics=[dict(label=k,value=v,scope=s) for k,v,s in metrics],
                method=[dict(label=k.capitalize(),value=v) for k,v in overview.items()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    folder = parser.parse_args().study
    save_report(folder / "desktop-study.json", build(folder))
