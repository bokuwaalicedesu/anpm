"""Publish measured routes, learning decisions and both answer grades in the native desktop."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path

METHOD = [
    ("Questions", "Use the six original prompts verbatim and in their published order. Both passes use the same PNGs, numeric inputs and frozen calendar instant. The quote receipt and timestamp appear in each pass."),
    ("Teacher", "Inkling 2 Mini runs on a single RTX 4070 through pinned upstream llama.cpp with the vision projector, seed 42, temperature zero, prompt caching disabled and all remaining context available."),
    ("Checks", "Check numerical results, source attribution, temperature units, rendered SVG text, working offline museum controls and a working radio logger on original and changed operands. The independent artifact grader runs in offline sandboxed Chromium."),
    ("Timing", "One sample per case and arm. Times use a monotonic clock. They include evidence preparation, routing where enabled, the model or graph and artifact delivery. Misses also include the qualification and checkpointing needed to learn. Independent post-delivery scoring of a hit or bypass is recorded separately."),
]
LIMIT = ("The six task families and their typed operation vocabulary are engineered and known to the evaluator. "
         "Each image is a synthetic, legible, labelled fixture. This trial measures constrained transfer on those inputs. "
         "OCR is additional CPU inference. Zero Inkling tokens measures avoided Inkling work, not the FLOPs of the whole system.")
USES = {"fresh-01":"bind the bag quantity and multiply it by the unit quote",
        "fresh-05":"read the two labelled temperature scales",
        "fresh-06":"apply the Celsius-to-Fahrenheit equation",
        "fresh-09":"read exhibit labels, then build interactive tabs and their panels",
        "fresh-11":"resolve the next local weekday and render it on a ticket",
        "fresh-13":"read both tuner values, compute their signed difference and generate a logger"}


def read(path):
    return json.loads(path.read_bytes())


def fmt(milliseconds):
    return f"{milliseconds/1000:.3f} s" if milliseconds >= 1000 else f"{milliseconds:.3f} ms"


def arm(row, scope):
    return {"route": row["route"], "route_kind": row["route_kind"], "grade": "Pass" if row["grade"]["pass"] else "Failed",
            "elapsed_ms": row["elapsed_ms"], "positions": row["positions"], "timing_scope": scope}


def matched_controls(folder, subject, rows):
    """Find the most recent locally measured compatible bypass independently for each request."""
    published = Path(__file__).resolve().parents[1] / "docs/experiments/2026-12-07-grounded-control/run.json"
    candidates = []
    for path in folder.parent.glob("grounded-six-*/run.json"):
        try:
            ctrl = read(path)
        except (OSError, ValueError):
            continue
        if ctrl.get("mode") == "inkling-only" and ctrl.get("status") == "complete":
            candidates.append((ctrl.get("finished_utc",""), path, ctrl))
    candidates.sort(key=lambda c:c[0], reverse=True)
    if published.is_file() and published.resolve() != (folder/"run.json").resolve():
        candidates.append(("", published, read(published)))
    found = {}
    env = read(folder/"environment.json")
    for _,path,ctrl in candidates:
        if ctrl.get("mode") != "inkling-only" or ctrl.get("status") != "complete":
            continue
        if any(subject.get(k) != ctrl.get(k) for k in ("model","ctx","model_parameters","clock_fixture","server_build")):
            continue
        control_env = path.parent/"environment.json"
        if not control_env.is_file() or read(control_env).get("sha256") != env.get("sha256"):
            continue
        by_id = {r["id"]:r for r in ctrl["phases"]["control"]}
        for row in rows:
            key = row["id"]
            direct = by_id.get(key)
            wanted = row.get("model_request_sha256") or row.get("bypass_input_sha256")
            if (key not in found and direct and wanted and wanted == direct.get("model_request_sha256")
                    and row["prompt"] == direct["prompt"] and row["evidence"] == direct["evidence"]):
                found[key] = (direct, os.path.relpath(path,folder))
        if len(found) == len(rows):
            break
    return found


def summary(folder):
    run = read(folder/"run.json")
    if run["status"] != "complete":
        raise ValueError("Six completed trials required before publishing")
    paired = run["mode"] == "paired"
    persistent = run["mode"] == "persistent"
    first = next(iter(run["phases"].values()))
    second = run["phases"].get("second", [])
    controls = matched_controls(folder, run, first) if paired or persistent else {}
    phases = list(run["phases"].values())
    if any(len(rows) != 6 for rows in phases):
        raise ValueError("Every phase must contain six requests")
    study = {"schema":"anpm.desktop-study.v1", "iteration":"grounded-pathways",
             "title":"Six grounded requests: first encounter and reuse" if paired else ("Six grounded requests: growing persistent ANPM" if persistent else "Six grounded requests: Inkling bypass control"),
             "description":"Who answered, what changed in memory and how long did each request take?",
             "arm_names":["First · teach from empty", "Second · same store"] if paired else [("Persistent ANPM" if persistent else "Inkling bypass"), "Single pass"],
             "rerun_key":"grounded-pairs" if paired else ("grounded-persistent" if persistent else "grounded-inkling"),
             "cases": [], "pairs": [], "metrics": [], "sources":["README.md", "run.json", "environment.json"],
             "method":[{"label":k,"value":v} for k,v in METHOD]}
    questions = ("What can an empty ANPM learn from six supported Inkling answers, and which repeats can it execute?"
                 if paired else ("Which requests can the existing durable ANPM answer using its currently admitted paths?" if persistent else "How long does ordinary Inkling take on the same six inputs when ANPM is bypassed?"))
    results = []
    for name, rows in run["phases"].items():
        passed = sum(r["grade"]["pass"] for r in rows)
        total = sum(r["elapsed_ms"] for r in rows)
        count = sum(r["model_calls"] for r in rows)
        results.append(f"{name.capitalize()} passed {passed}/6 in {fmt(total)} with {count} Inkling calls.")
        study["metrics"].append({"label":name.capitalize()+" elapsed", "value":fmt(total),
                                 "scope":f"Sequential total for 6 requests, {passed}/6 independent checks passed."})
    result = " ".join(results)
    architecture = ("A typed binder selects a candidate contract. Missing contracts go to Inkling for an answer and proposed operation graph. "
                    "The admission guard checks the answer and validates the chosen edges. An admitted graph uses fresh bindings and grounded inputs.")
    study["overview"] = {"purpose":questions, "architecture":architecture,
                         "baseline":"First pass through the growing ANPM on six different tasks." if paired else
                                    ("Start with the normal configured persistent store, keep both prior and new admissions." if persistent else "All six supported requests sent directly to Inkling. No ANPM store is opened."),
                         "candidate":"Repeat the six on the same learned store." if paired else "One measured pass only.",
                         "method":METHOD[-2][1], "result":result,"limits":LIMIT}
    second_scope_name = "Evidence, serving and artifact delivery; misses include acquisition"
    first_scope = ("Evidence, routing, serving, teacher verification, graph compilation and durable admission on miss"
                   if paired else second_scope_name if persistent else "Evidence, direct ordinary generation and artifact delivery; grading outside timer")
    second_scope = "Evidence, routing, graph execution and artifact delivery; misses include acquisition"
    lines = ["# " + study["title"], "", questions, "", result, "",
             "| Request | " + ("First, teaching | Second, reuse | Second route | What happened" if paired else
                                ("Growing ANPM | Route | Checks" if persistent else "Inkling only with supplied inputs | Route | Checks")) + " |",
             "| --- | " + ("---: | ---: | --- | ---" if paired else "---: | --- | ---") + " |"]
    for i,a in enumerate(first):
        k = a["id"]
        b = second[i] if paired else None
        if b and a["id"] != b["id"]:
            raise ValueError("Paired requests must have matching identities")
        learn = a.get("learning", {})
        ops = learn.get("program") or []
        actual = b or a
        if "execution" in actual:
            reason = "The stored contract matched. ANPM used the current input to " + USES[k] + "."
            if "OCR" in actual["route"]:
                reason += " The local OCR engine read the PNG again."
        else:
            reason = actual["reason"]
        details = {"case_id":k, "prompt":a["prompt"], "first_answer":a["answer"], "second_answer":b["answer"] if b else None,
                   "why":reason, "learned":learn.get("reason"), "proposed_and_admitted_steps":ops,
                   "initial_qualifier":learn, "evidence":actual["evidence"],
                   "first_checks":a["grade"], "second_checks":b["grade"] if b else None,
                   "first_answer_ms":a["answer_ready_ms"], "teacher_request_ms":a.get("model_call_ms"),
                   "teacher_compiler_ms":a.get("compiler_ms"), "first_check_ms":a["grade_ms"],
                   "learning_and_checkpoint_ms":a.get("learning_ms"), "first_positions":a["positions"],
                   "second_positions":b["positions"] if b else None, "first_model_calls":a["model_calls"],
                   "second_model_calls":b["model_calls"] if b else None, "first_route":a["route"],
                   "first_artifact":a.get("artifact"),"second_artifact":b.get("artifact") if b else None}
        if paired:
            details.update(first_admission={"decision":"admitted" if learn.get("admitted") else "rejected"},
                           second_admission={"decision":"hit" if "execution" in b else "unavailable","reason":reason},
                           executed_program=ops if "execution" in b else [],
                           executed_nodes=b.get("execution",{}).get("nodes"),
                           before_ram=a["before"]["resident_bytes"], after_ram=a["after"]["resident_bytes"],
                           disk_after_admission=a["after"]["checkpoint_bytes"])
        case = {"name":k,"group":actual["route"], "expected":"Correct complete answer", "predicted":actual["route"],
                "correct":actual["grade"]["pass"],"outcome":"Pass" if actual["grade"]["pass"] else "Failed",
                "details":details}
        study["cases"].append(case)
        candidate = arm(b, second_scope) if b else {"route":"No second pass","grade":"Not run","elapsed_ms":None,"positions":None}
        side_a = arm(a, first_scope)
        side_a["reason"] = (reason if persistent else a["reason"]) + (" " + str(learn.get("reason") or "") if learn else "")
        if b:
            candidate["reason"] = reason
        pair = {"id":k,"name":a["name"],"prompt":a["prompt"],"diagnosis":reason,
                "baseline":side_a, "candidate":candidate}
        if k in controls:
            ctrl, source = controls[k]
            pair["inkling_control_ms"] = ctrl["elapsed_ms"]
            details["independent_bypass"] = {"route":ctrl["route"],"elapsed_ms":ctrl["elapsed_ms"],
                "evidence":ctrl["evidence"],"time_scope":"Evidence, inference and delivery, excluding post-hoc grading",
                "source":source,"grade":ctrl["grade"]["pass"],"matching_input_sha256":ctrl["model_request_sha256"]}
        study["pairs"].append(pair)
        if paired:
            lines.append(f'| {a["name"]} | {fmt(a["elapsed_ms"])} | {fmt(b["elapsed_ms"])} | {b["route"]} | {reason} |')
        else:
            lines.append(f'| {a["name"]} | {fmt(a["elapsed_ms"])} | {a["route"]} | {case["outcome"]} |')
    if paired:
        compiler_ms = sum(r.get("compiler_ms",0) for r in first)
        compiler_positions = sum(r.get("compiler_positions",0) for r in first)
        first_positions = sum(r["positions"] for r in first)
        warm_positions = sum(r["positions"] for r in second)
        first_answers = sum(r.get("model_call_ms",0) for r in first)
        lines.extend(["","## Cost of learning and reusing", "",
                      f'The first six requests measured {fmt(first_answers)} in ordinary answer generation and '
                      f'{fmt(compiler_ms)} in additional model calls proposing reusable graphs. '
                      f'Ordinary answers used {first_positions-compiler_positions:,} Inkling positions and compilation used '
                      f'{compiler_positions:,}. Repeat requests used {warm_positions:,} Inkling positions. '
                      'Routing, evidence preparation, grading for admission, executing proposed programs and writing the '
                      'checkpoints also contribute to the first-pass total. Second-pass OCR reads the image pixels again.'])
        study["metrics"].extend([
            {"label":"Inkling graph compiler time","value":fmt(compiler_ms),"scope":f"{compiler_positions:,} positions in compiler calls."},
            {"label":"Inkling positions on repeat","value":f"{warm_positions:,}","scope":"Sum of all evaluated Inkling positions including any fallback or compiler call."}])
    if controls:
        lines.extend(["", "## Direct Inkling control", "",
                      "Each matched case uses the same model, request payload and evidence. The bypass makes one answering call.",
                      "", "| Request | Direct Inkling | Measured first or persistent pass | Measured repeat |",
                      "| --- | ---: | ---: | ---: |"])
        for pair in study["pairs"]:
            direct = pair.get("inkling_control_ms")
            repeat = pair["candidate"].get("elapsed_ms")
            lines.append(f'| {pair["name"]} | {fmt(direct) if direct is not None else "Unmatched evidence"} | '
                         f'{fmt(pair["baseline"]["elapsed_ms"])} | {fmt(repeat) if repeat is not None else "Single pass"} |')
        lines.extend(["", *(f"[Matched bypass receipts]({name})" for name in sorted({p for _,p in controls.values()}))])
    if run.get("final_memory") is not None:
        f = run["final_memory"]
        study["sources"].append("learned-graph.json")
        lines.extend(["", "## " + ("Persistent store observations" if persistent else "What was admitted"), "",
                      "| Request | Paths after request | RAM after | Checkpoint bytes after | Answering Inkling time | Graph proposal time | Accepted instructions |",
                      "| --- | ---: | ---: | ---: | ---: | ---: | --- |"])
        for a in first:
            m = a["after"]; ops = a.get("learning",{}).get("program", [])
            lines.append(f'| {a["name"]} | {m["resident_records"]} | {m["resident_bytes"]:,} B | {m["checkpoint_bytes"]:,} B | '
                         f'{fmt(a.get("model_call_ms",0))} | {fmt(a.get("compiler_ms",0))} | {", ".join(ops) if ops else "No new graph"} |')
        lines.extend(["",f'The store began with {run["initial_memory"]["resident_records"]} resident contracts using {run["initial_memory"]["resident_bytes"]:,} B and ended at '
                      f'{f["resident_bytes"]:,} B retained, with {f["checkpoint_bytes"]:,} B of durable checkpoint files. '
                      'Disk totals exclude standalone research receipts, screenshots and grading artifacts. '
                      '[Snapshot, operation graph and teacher evidence](learned-graph.json)'])
        study["metrics"].append({"label":"ANPM-owned RAM after the run","value":f'{f["resident_bytes"]:,} B',
                                 "scope":f'{f["resident_records"]} admitted contracts, {f["checkpoint_bytes"]:,} B on disk.'})
    lines.extend(["","## Method and reproduction", "", *(f"**{k}.** {v}\n" for k,v in METHOD),
                  f'The installed GPU server fitted {run["ctx"]:,} positions. This run used {run["quote_mode"]}. '
                  f'The calendar reference was {run["clock_fixture"]}. Model startup, fixture drawing, environment hashing and report I/O are outside request timers.',
                  "",LIMIT,"","Run from the Linux checkout using a fresh directory. The output quote file is reusable to pin evidence. "
                  "Omit the quote option to get a new vendor observation on each pass.","",
                  chr(96)*3+"bash",
                  'out=$(mktemp -d /tmp/anpm-grounded-six.XXXXXXXX)',
                  "ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh "+' "$HOME/.cache/anpm/viewer-browser-test/bin/python" '
                  +f'scripts/bench-grounded-pairs.py --mode {run["mode"]} --output "$out" --replay-quote '
                  +f'docs/experiments/{folder.name}/{first[0]["pass_name"]}/quote.json',chr(96)*3,"",
                  "[Raw responses, receipts, per-request counters and grades](run.json) · [Hardware, flags and model digests](environment.json)"])
    for phase in run["phases"]:
        artifacts = [f'[{r["artifact"]}]({phase}/{r["artifact"]})' for r in run["phases"][phase] if r.get("artifact")]
        lines.extend(["", phase.capitalize()+" artifacts. " + " · ".join(artifacts)])
    pilot_path = folder.parent / "2026-12-07-grounded-pairs-pilot" / "run.json"
    if paired and pilot_path.exists():
        lines.extend(["","A one-case preflight was interrupted to strengthen the admission gate before collecting the published trial. "
                      "The published trial starts again with an empty store and independently judges the graph's rendered answer before each durable admission. "
                      "[Preflight record](../2026-12-07-grounded-pairs-pilot/run.json)"])
    if (folder/"transfer.json").exists():
        transfer = read(folder/"transfer.json")
        study["sources"].append("transfer.json")
        score = sum(c["passed"] for c in transfer["cases"])
        guarded = sum(c["rejected"] for c in transfer["controls"])
        label = f'{score}/{len(transfer["cases"])} changed inputs; {guarded}/{len(transfer["controls"])} guard rejections'
        study["metrics"].append({"label":"Development transfer checks","value":label,
                                 "scope":"Changed values, alternate printed fixtures and unsupported input controls."})
        lines.extend(["","## Transfer after admission","",label+". [Changed-input and guard controls](transfer.json)"])
    if (folder/"heldout/results.json").exists():
        held = read(folder/"heldout/results.json")
        accepted = sum(c["status"] == "passed" for c in held["cases"])
        by_domain = {c["domain"]:c for c in held["cases"]}
        summary = f'{accepted}/{len(held["cases"])} correct graph answers on the independent frozen inputs.'
        misses = [c["domain"]+" ("+c["reason"]+")" for c in held["cases"] if c["status"] != "passed"]
        scope = " ".join((summary, "Abstentions or failures: "+", ".join(misses) if misses else "Every case passed."))
        study["metrics"].append({"label":"Independent held-out transfer","value":f'{accepted}/{len(held["cases"])}',"scope":scope})
        study["sources"] += ["heldout/frozen.json", "heldout/results.json"]
        for case,raw in zip(study["cases"], first):
            if raw.get("binding",{}).get("domain") in by_domain:
                sample = by_domain[raw["binding"]["domain"]]
                case["details"]["held_out_status"] = sample["status"]
                case["details"]["held_out_reason"] = sample["reason"]
        lines.extend(["",scope+" [Independent held-out panel and traces](heldout/results.json). "
                      "[Frozen requests](heldout/frozen.json)."])
        if (folder/"heldout/museum-ocr.json").exists():
            lines.extend(["","Tesseract read the museum sketch's arrow as a tilde. "
                          "The parser declined that binding. [OCR lines from the held-out drawing](heldout/museum-ocr.json)"])
    if (folder/"transfer-method.md").exists():
        study["sources"].append("transfer-method.md")
        lines.extend(["","[Transfer methodology, controls and reproduction](transfer-method.md)"])
    if (folder/"vision-parser-change.diff").exists():
        study["sources"].append("vision-parser-change.diff")
        lines.extend(["","The paired acquisition process imported its visual grammar before a development revision broadened two OCR patterns. "
                      "Both measured passes used that original import. Separate transfer and persistent-store runs used the later "
                      "grammar. The three original attachments were readable under both versions. "
                      "[Reversible source diff for the original parser](vision-parser-change.diff)"])
    (folder/"README.md").write_text("\n".join(lines)+"\n")
    (folder/"desktop-study.json").write_text(json.dumps(study, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    summary(parser.parse_args().folder)
