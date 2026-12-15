"""Show pre-batch, teacher and post-batch observations without charging deferrals as completed answers."""
from hashlib import sha256
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent
COHORTS = ("129-136","138-144","145-152","153-160","161-169")


def read(path):
    return json.loads(path.read_bytes())


def write(path, doc):
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False)+"\n")


def metric(label, value, scope):
    return dict(label=label, value=value, scope=scope)


def arm(row):
    assert row["status"] in ("local","deferred")
    local = row["status"]=="local"
    return dict(route="ANPM only" if local else "Offline deferral", elapsed_ms=row["ms"], positions=0,
                grade="See response" if local else "Needs Inkling",
                timing_scope="Full request" if local else "Time to deferral with Inkling disconnected",
                answer=row["answer"] or "No local answer. Inkling was disconnected.",
                reason=row["reason"] or "See the recorded stages for this request.")


def inputs(folder, label):
    data = read(folder/f"{label}.json")
    assert not data["socket_attempts"] and data["network_namespace"]
    panel=folder/("repeat.json" if label.startswith("repeat") else "fresh.json")
    assert data["panel_sha256"] == sha256(panel.read_bytes()).hexdigest()
    return data["rows"]


def add_batch(study, name):
    folder=ROOT/name
    foreground=read(folder/"batch/results.json")["rows"]
    records=read(folder/"measured.json")
    for prefix, group in [("", "Changed input"), ("repeat-", "Original repeat")]:
        before = inputs(folder, prefix+"before")
        after = inputs(folder, prefix+"after")
        for b, a, info, lesson in zip(before, after, records["rows"], foreground, strict=True):
            assert b["case"]==a["case"]
            c = a["case"]
            ordinal = c["ordinal"]
            assert info["ordinal"]==ordinal
            key=("R" if prefix else "F")+str(ordinal)
            title=f"{key} · {group}"
            ideal = c.get("criterion") or "Complete answer to the original public input"
            earlier, later = arm(b), arm(a)
            issue = info.get("teaching_issue") or info.get("decision")
            later["reason"] += " The review of the corresponding public input recorded “"+str(issue)+"”."
            question=c["prompt"]
            study["pairs"].append(dict(id=key, name=title, prompt=question, baseline=earlier, candidate=later))
            details=dict(case_id=key, prompt=question, criterion=ideal, local_answer=a["answer"] or "No local answer",
                         source_question=lesson["prompt"], source_route=info["route"], source_answer=lesson["answer"],
                         source_foreground_seconds=round(info["answer_ms"]/1000,3), source_end_condition=info["finish"],
                         source_prompt_positions=lesson["prompt_rows"],source_decode_positions=lesson["decode_rows"],
                         training_decision=info["decision"],training_issue=issue,background_followups=info["followup_decisions"])
            study["cases"].append(dict(name=title,group=group,expected=ideal,predicted=later["route"],
                           outcome=later["grade"],correct=None if a["status"]=="local" else False,
                           route_explanation=later["reason"],details=details))
    summary = records["summary"]
    elapsed=summary["supervised_wall_s"]
    jobs=len(foreground)
    study["metrics"].append(metric("Sources "+name.replace("-","–"),f"{elapsed:.1f} s · {jobs} lessons",
                   f"Supervised batch wall time. Mean {elapsed/jobs:.2f} s per source. Includes teacher work and review."))
    for file in ("training.json","fresh.json","freeze.sha256","before.json","after.json",
                 "batch/results.json","repeat-before.json","repeat-after.json","measured.json","ram.json"):
        if (folder/file).is_file():
            study["sources"].append(str((folder/file).relative_to(ROOT)))


def main():
    measured = read(ROOT/"measured.json")
    summary=measured["summary"]
    assert list(sorted(measured["batches"]))==list(COHORTS), "Use the completed, metered study."
    study=dict(schema="anpm.desktop-study.v1", iteration="purchase-transfer",
               title="Phase 3 · What transferred from 40 public lessons?",
               description="Frozen source changes and verbatim repeats. The ordinary background learner was active during the public calls.",
               arm_names=["Before batch · offline", "After batch · offline"],
               overview={},method=[],metrics=[],pairs=[],cases=[],sources=[])
    total=summary["sources"]
    direct=summary["charges"]["foreground"]
    all_calls=summary["charges"]["all"]
    success = {group:values["status"].get("local",0) for group,values in summary["offline"].items()}

    study["overview"]=dict(
        purpose="Can ANPM answer changed public examples after learning from each batch of Inkling calls?",
        architecture="Inkling answers the original prompts. The ordinary teaching loop checks each proposal and follows up on missed interpretations.",
        baseline="The growing ANPM immediately before each batch. The control pairs measure only disconnected inference.",
        candidate="The same ANPM after native calls and review. Each question starts a new conversation.",
        method="Test the original questions and newly written variants in isolated network namespaces. Inspect the corresponding Inkling response and teaching decision under Cases.",
        result=f"All {total} source requests received a teacher or local result. Changed inputs had {success['before']} local responses before and {success['after']} after. Original repeats had {success['repeat-before']} before and {success['repeat-after']} after.",
        limits="The test records local responses and deferrals. It does not infer open-ended writing quality from a completed model call. Later targeted math qualification is a separate experiment.")
    for name, a,b in [("Changed inputs", "before", "after"),("Original repeats","repeat-before","repeat-after")]:
        study["metrics"].append(metric(name+" · local responses",f"{success[a]}/{total} → {success[b]}/{total}",
                                       "One offline request before and after its training batch."))
    study["metrics"].extend([
        metric("Foreground teacher responses",f"{direct['calls']:,} calls",f"{direct['prompt']+direct['decode']:,} Inkling positions on original public prompts."),
        metric("Median foreground latency",f"{summary['median_foreground_ms']/1000:.3f} s","Time to an answer on the original source request."),
        metric("Total teaching cost",f"{all_calls['calls']:,} native calls",
                f"{all_calls['prompt']:,} prompt and {all_calls['decode']:,} decode positions including foreground, review and follow-ups."),
        metric("Lowest available RAM", ", ".join(f"{k.replace('_',' ')} {p:.1f}%" for k,p in summary["minimum_available_percent"].items()),
               "The supervisor stops work if available memory reaches the 10% reserve."),
    ])
    study["method"]=[
        dict(label="Source selection", value="Public stream positions 129 through 169. Source 137 was excluded from training and grading. Forty eligible records remain."),
        dict(label="Source defects", value="Source 146 misidentifies the final letter of a word. Source 152 has an ambiguous payment comparison. The changed questions make those requirements explicit."),
        dict(label="Reading the pairs", value="F means newly written wording and values. R is an exact source repeat. Both timers measure the offline route. Look in Cases for the original teacher response and its latency."),
        dict(label="Resources", value="Native calls and teacher reviews are counted separately. Batch durations include waiting. Timing differences between batches cannot isolate the effect of batch size."),
    ]
    if "--follow-on" in sys.argv:
        study["title"] = f"Phase 3 · {total} subsequent public lessons"
        study["method"][0]["value"] = "The next three consecutive public batches cover 170 through 193."
        study["method"][1] = dict(label="Source check",value="Changed tasks specify an explicit input/output contract for coding and mathematical questions.")
        study["overview"]["limits"] = "Each batch uses the version of the learner active at its start. Requested output quality is evaluated separately from teacher completion."
    for name in COHORTS:
        add_batch(study,name)
    study["sources"].extend(f for f in ("measured.json","README.md","preflight.json") if (ROOT/f).is_file())
    write(ROOT/"desktop-study.json",study)
    print(study["overview"]["result"])


if __name__=="__main__":
    if "--follow-on" in sys.argv:
        ROOT = ROOT / "follow-on"
        COHORTS = ("170-177", "178-185", "186-193")
    main()
