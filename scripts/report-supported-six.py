"""Publish the supported six-task run and its historical controls in the desktop."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/experiments/2026-12-07-skill-pairs/paired.json"
METHOD = [
    ("Original control", "Six original prompts in published order. Text-only teacher generated the first answer on a 2,048-token context. The generation ceilings were 1,024 tokens for ordinary prompts and 256 for the clock-aware request. The baseline column measures the model-client call. Earlier repeated-run routes and grades are also shown per case."),
    ("Supported run", "One genuine Inkling call per prompt, same wording. The harness supplies task-specific delivery instructions and required evidence. Attachments are three new researcher-drawn fixtures; the original requests omitted them. No expected visual answers were sent as text."),
    ("Model and token budget", "The GGUF declares 1,048,576 context positions. Pinned llama.cpp auto-fitted the single GPU slot with a Q8_0 KV cache and a 1,280 MiB fit target. max_tokens = -1 requests all remaining slot capacity, with no context shift; prompt and image tokens share the slot. Full available context and output capacity differ."),
    ("Tool inputs", "The quote tool fetched a public one-pound rolled-oats retail variant and preserved metadata for replay. The calendar used the original fixed experiment instant in Asia/Seoul. Visual tasks used the pinned native Q8 vision projector. The model generated the arithmetic answers and artifact contents."),
    ("Artifact checks", "A sandboxed offline Chromium instance switched both museum exhibits and verified the displayed content. The ticket was XML-parsed and rendered to check visible text. The generated radio logger ran in an isolated worker with the original pair and two changed inputs. Grades and accepted assertions are in grades.json."),
    ("Timing", "Supported time covers evidence retrieval, model call and artifact extraction. Image creation, model startup and the independent grading are outside the timers. Each case has one observation. The earlier arm differs in backend build, prompt policy, context, KV precision, attachments and tools."),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    run = json.loads((folder / "run.json").read_bytes())
    prior = json.loads(ARCHIVE.read_bytes())
    grades = json.loads((folder / "grades.json").read_bytes())["cases"]
    if run["status"] != "complete" or len(run["cases"]) != 6:
        raise ValueError("Six completed cases required")
    passed = sum(row["pass"] for row in grades.values())
    total = sum(row["elapsed_ms"] for row in run["cases"])
    overview = {"purpose":"Can the local Inkling model finish all six earlier compound requests when it can see the images, get a quote and use the available token window?",
                "architecture":"A multimodal Inkling server receives the user prompt and task-specific evidence. Static JS/HTML/SVG files are extracted from its answers and run through independent checks.",
                "baseline":"Ordinary text-only Inkling from the original paired experiment. Four cases had missing evidence. Of the two gradable tasks one passed.",
                "candidate":"The same six user prompt strings with a larger context, a quote connector, a calendar tool and image attachments as needed.",
                "method":METHOD[4][1], "result":f"{passed}/6 assisted cases passed all checks in {total/1000:.2f} s of sequential request time.",
                "limits":"The changed inputs and serving configuration limit causal interpretation. The score describes a supported Inkling workload. ANPM did not execute any of these new answers."}
    study={"schema":"anpm.desktop-study.v1","iteration":"supported-inkling",
           "title":"Can Inkling complete the original six with tools and attachments?",
           "description":overview["purpose"],"arm_names":["Original text-only run","Supported Inkling run"],
           "overview":overview,"method":[{"label":a,"value":b} for a,b in METHOD],"metrics":[],
           "cases":[],"pairs":[],"sources":["README.md","run.json","grades.json","quote.json","environment.json","pre-run-sources.sha256"]}
    def metric(label, value, scope):
        study["metrics"].append({"label":label,"value":value,"scope":scope})
    metric("Supported tasks passed",f"{passed}/6","Completed visible answer, evidence-based outcome and delivered artifact behavior when requested.")
    metric("Earlier text-only results","1 passed · 1 failed · 4 missing inputs","Two originally gradable requests. The four missing-input cases had no numeric task grades.")
    metric("Active context",f"{run['ctx']:,} positions","One sequence shared by input tokens, image embeddings and generated output.")
    metric("Output ceiling","All remaining context","Server and client generation ceilings are −1. Early EOS remains enabled.")
    metric("ANPM graph executions","0","All six supported requests generated an Inkling answer.")
    rows=[]
    for old,row in zip(prior["cases"],run["cases"]):
        assert old["id"] == row["id"] and old["prompt"] == row["prompt"]
        k=row["id"]; grade=grades[k]; base=old["baseline"]; repeat=old["candidate"]
        route=("Inkling only" if k=="fresh-06" else "Inkling + vision" if k in ("fresh-05","fresh-09","fresh-13") else "Inkling + tools")
        previous_second="ANPM only" if repeat["route"]=="ANPM skill" else "ANPM → Inkling fallback"
        states=grade["checks"]
        details={"prompt":row["prompt"],"first_answer":base["trace"]["answer"],"second_answer":row["answer"],
                 "original_ordinary_route":"Inkling only","original_ordinary_grade":base["grade"],
                 "original_repeated_route":previous_second,"original_repeat_ms":repeat["elapsed_ms"],
                 "original_repeat_grade":repeat["grade"],"supported_route":route,"supported_checks":states,
                 "evidence":row["evidence"],"artifact":row.get("artifact"),"artifact_check":grade["artifact_probe"],
                 "model_call_ms":row.get("model_call_ms"),"input_and_tools_ms":row.get("input_and_tool_ms"),
                 "completion_tokens":row["usage"]["completion_tokens"],"finish":row["finish"]}
        label="Pass" if grade["pass"] else "Failed check"
        study["cases"].append({"name":k,"group":route,"expected":"Complete original task with supporting evidence",
          "predicted":label,"correct":grade["pass"],"outcome":label,"details":details})
        study["pairs"].append({"id":k,"name":old["name"],"prompt":row["prompt"],
           "baseline":{"route":"Inkling only","route_kind":"inkling_only","grade":base["grade"]["label"],"elapsed_ms":base["elapsed_ms"],"positions":base["positions"],"timing_scope":"Historical ordinary model-client wall time"},
           "candidate":{"route":route,"route_kind":"inkling_only" if route=="Inkling only" else "inkling_tools",
                        "grade":label,"elapsed_ms":row["elapsed_ms"],"positions":row["usage"]["total_tokens"],
                        "timing_scope":"Evidence, multimodal request and artifact extraction; validation excluded"}})
        rows.append(f"| {old['name']} | {base['grade']['label']} | {previous_second} | {route} | {label} | {row['usage']['completion_tokens']:,} | {row['elapsed_ms']/1000:.2f} s |")
    if (folder / "initial-grades.json").is_file():
        study["method"].append({"label":"Museum grading correction", "value":"The first page-wide test scored 5/6 because the sketch itself asks for notes naming both exhibits. The corrected check selected each tab and read its visible exhibit panel. The first model answer and HTML were reused. Three deliberately broken artifact copies failed their corresponding probes."})
        study["sources"] += ["initial-grades.json", "negative-controls.json", "grader-correction.diff"]
    study["sources"] = [name for name in study["sources"] if (folder / name).is_file()]
    (folder/"desktop-study.json").write_text(json.dumps(study,ensure_ascii=False,indent=2)+"\n")
    q=json.loads((folder/"quote.json").read_bytes())
    text=["# Inkling with a larger window, tools and visual inputs","",overview["result"],"",
          "| Original request | Text-only outcome | Earlier repeat route | Current route | Supported outcome | Generated tokens | Full request |",
          "| --- | --- | --- | --- | --- | ---: | ---: |",*rows,"","## Evidence and delivery","",
          f"The retail query observed USD {q['price']} per {q['size']} at {q['fetched_utc']}. It fetched the US retail variant and excluded tax and shipping. Reproduction can use the saved quote. [Merchant product page]({q['page']}) · [Quote receipt](quote.json)",
          "","The [oven dial](oven.png), [museum sketch](museum.png) and [radio panel](radio.png) are original benchmark fixtures created for this follow-up. The model received their PNG pixels. The clock tool used the prior study's fixed instant, December 7 at 12:00 UTC, to determine tomorrow in Seoul.",
          "","[Museum page](museum.html) · [Ticket](ticket.svg) · [Radio script](radio.js) · [Artifact checks and captured console log](grades.json)",
          "","## Method","",*[f"**{a}.** {b}\n" for a,b in METHOD],
          *([f"**Museum grading correction.** {study['method'][-1]['value']} [First grading record](initial-grades.json) · [Fault controls](negative-controls.json) · [Exact grader change](grader-correction.diff)", ""] if (folder/"initial-grades.json").is_file() else []),
          f"The active window for this run was {run['ctx']:,} positions. The supported runs ended after {min(r['usage']['completion_tokens'] for r in run['cases']):,}–{max(r['usage']['completion_tokens'] for r in run['cases']):,} generated tokens. Output time includes generation up to the model's stop signal.",
          "", "## Reproduce in WSL","", "From the project root, run the collection and verification commands below. The installed article-study Playwright environment provides Chromium. The launcher temporarily lends the GPU to the study, then restores the earlier native service when it was active. Use a new output directory. Use the quote option to reproduce the archived quote, or omit it to obtain a current public quote.","",
          chr(96)*3+"bash",'out=$(mktemp -d /tmp/anpm-six-supported.XXXXXXXX)',
          'py="$HOME/.cache/anpm/viewer-browser-test/bin/python"',
          "ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh bash -ec '",
          '  "$1" scripts/record-supported-six-env.py "$2/environment.json"',
          '  "$1" scripts/bench-supported-six.py --output "$2" --replay-quote docs/experiments/2026-12-07-six-supported/quote.json',
          chr(39)+' _ "$py" "$out"',
          '"$py" scripts/grade-supported-six.py "$out"', '"$py" scripts/check-supported-six-controls.py "$out"', '"$py" scripts/report-supported-six.py "$out"',chr(96)*3,"",
          "The runtime records source hashes and exact per-case prompts, model arguments, receipts and native usage. [Runtime](run.json) · [Validation](grades.json) · [This run's hardware, model, projector and context](environment.json) · [Original six-request study](../2026-12-07-skill-pairs/README.md)",""]
    (folder/"README.md").write_text("\n".join(text))


if __name__=="__main__":
    main()
