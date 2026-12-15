"""Produce the desktop study and a human-readable, per-arm experimental record."""

from pathlib import Path
import hashlib
import json

from inkling import save_report


def asset_index(folder, run):
    root = folder / "assets"
    if not root.is_dir():
        return None
    index = root / "index.json"
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path != index:
            data = path.read_bytes()
            files[str(path.relative_to(folder))] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
    cases = {
        row["id"]: {arm: row["trace"][arm]["assets"] for arm in ("inkling", "anpm")}
        for row in run["cases"]
    }
    save_report(
        index,
        {
            "schema": "anpm.experiment-assets.v1",
            "cases": cases,
            "files": files,
            "origins": {
                "answer.txt": "Actual arm response",
                "receipt.svg": "Shared display renderer",
                "receipt.png": "Rasterization of the shared SVG",
            },
        },
    )
    return str(index.relative_to(folder))


def publish(folder, run):
    training = run.get("training", {})
    lessons = training.get("lessons", [])
    mode = run["mode"]
    direct_only = mode == "inkling-only"
    title = {
        "study": "A new request from two learned pathways",
        "train": "Continual training on the growing ANPM",
        "compare": "Live two-pathway comparison",
        "inkling-only": "Inkling alone on the composition prompt",
    }[mode]
    fmt = lambda x: "—" if x is None else (f"{x:.3f} ms" if x < 1000 else f"{x / 1000:.3f} s")
    method = [
        (
            "Inputs",
            "Two project-authored lessons and a separately frozen evaluation panel. The training and evaluation sources are disjoint. The composite is absent from the training stream.",
        ),
        (
            "Storage",
            "Use the ordinary persistent RAM store by default. The durable curriculum journal is adjacent to its model data. Checkpoint digests bracket the evaluation. Restarting the journal checks and reuses completed lessons.",
        ),
        (
            "Computation",
            "Bind price and parameter to a teacher equation. Qualify with exact rational arithmetic, unlike-input tests and comparison against rival arithmetic nodes. For a composite, identify the stated action order and connect the first graph's output to the second graph's amount input.",
        ),
        (
            "Teacher and CPU worker",
            "Inkling uses the same local checkpoint and native observer on the RTX 4070. The money compiler parses the teacher's visible equation on a worker thread. These two jobs issue zero compiler model calls. Training's teacher answer and fsynced queue receipt are timed separately from background proof and checkpointing.",
        ),
        (
            "Timing",
            "Direct wall time includes the local model-client request. Hybrid wall time includes binding, lookup, computation, node trace and any actual ordinary fallback call. Study file writes, receipt rendering, screenshots and external grading run outside both clocks.",
        ),
        (
            "Assets",
            "Raw answers are saved as text. The same presentation renderer turns an answer into receipt.svg and receipt.png when the first line has a monetary result. These images visualize the answers; neither route was required to draw an image.",
        ),
        (
            "Scope",
            "One local GPU, one native serving slot and one timing observation per evaluation prompt. Price/fee/discount binding and ordering markers are bounded grammars; the study does not establish arbitrary composition or general language understanding.",
        ),
    ]
    if mode in ("compare", "inkling-only"):
        method[0] = (
            "Input",
            "The selected user prompt is sent to ordinary Inkling with the one-line monetary answer policy. A custom prompt has no reference grade unless a separate expected result is provided.",
        )
        method[3] = (
            "Teacher",
            "The ordinary route uses the same local Inkling checkpoint and sampler for the independent control and for any fallback.",
        )
    names = {
        "forward": "Add USD 8, then discount by 25%",
        "reverse": "Discount by 25%, then add USD 8",
        "changed": "New amounts and rate",
        "unordered": "The order is unspecified",
        "missing": "The fee amount is missing",
        "extra": "Unbound sales tax",
        "custom": "Your request",
    }
    pairs = []
    cases = []
    metrics = []

    def metric(label, value, scope):
        metrics.append(dict(label=label, value=value, scope=scope))

    lines = [f"# {title}", ""]
    if lessons:
        lines += [
            "## Training on the permanent store",
            "",
            "| Lesson | Teacher answer | Inkling before / after | Trainer foreground | Durable handoff | Background qualification | Admission |",
            "| --- | --- | --- | ---: | ---: | ---: | --- |",
        ]
        for index, l in enumerate(lessons):
            r = l["receipt"]
            c = l["completion"]
            a = l["receipt"]["answer"]
            bracket = (
                " / ".join(
                    fmt(run[k][index]["elapsed_ms"])
                    for k in ("lesson_controls_before", "lesson_controls_after")
                    if k in run
                )
                or "—"
            )
            lines += [
                f"| {l['operation']} | {a['answer'].splitlines()[0]} | {bracket} | {fmt(r['foreground_ms'])} | {fmt(r.get('enqueue_ms'))} | {fmt(c['training_ms'])} | {c['status']} |"
            ]
            q = c["result"].get("qualification", {})
            metric(
                l["operation"] + " queue handoff",
                fmt(r.get("enqueue_ms")),
                "Durable journal after model returns",
            )
            metric(
                l["operation"] + " rival expressions",
                str(q.get("type_compatible", "—")),
                "Observed tree with single-op substitutions and operand reversals; not an enumeration of every possible program",
            )
        if "lesson_controls_before" in run:
            lines += [
                "",
                "The first and last ordinary calls bracket each trainer timing. The execution order was ordinary fee and discount, training fee and discount without a join between them, then ordinary discount and fee. A two-lesson comparison has insufficient replication to establish a GPU throughput or negligible-latency guarantee.",
                "",
            ]
        elif all(lesson["receipt"].get("reused_job") for lesson in lessons):
            lines += [
                "",
                "All training receipts came from durable history. Background qualification times describe their original acquisition; no new teacher calls were made.",
                "",
            ]
    if "initial_memory" in run:
        a, b = run["initial_memory"], run["final_memory"]
        for k in ("resident_bytes", "checkpoint_records", "checkpoint_bytes"):
            metric(
                k.replace("_", " ").capitalize(),
                f"{a[k]} → {b[k]}",
                "Entire growing ANPM before and after",
            )
        lines += [
            f"Persistent store grew from {a['checkpoint_records']} to {b['checkpoint_records']} records, "
            f"from {a['resident_bytes']:,} to {b['resident_bytes']:,} bytes of owned RAM and from {a['checkpoint_bytes']:,} "
            f"to {b['checkpoint_bytes']:,} checkpoint bytes.",
            "",
        ]
    if run["cases"]:
        lines += [
            "## Paired requests",
            "",
            "| Request | Inkling direct | ANPM-enabled | Route | Outcome |",
            "| --- | ---: | ---: | --- | --- |",
        ]
    for row in run["cases"]:
        tr = row["trace"]
        left = tr["inkling"]
        right = tr["anpm"]
        check = row["check"]
        grade = (
            "Passed"
            if check.get("graph_value") and check.get("graph_order")
            else "Correct deferral"
            if check.get("guard_abstained")
            else "Not run"
            if direct_only
            else "Observed"
            if "expected_value" in check
            else "Failed"
        )
        ref = (
            "Pass"
            if check.get("direct_value")
            else "Failed"
            if check.get("direct_value") is False
            else "Observed"
        )
        arms = {
            "baseline": {
                "elapsed_ms": left["elapsed_ms"],
                "positions": left["positions"],
                "route_kind": "inkling_only",
                "route": "Inkling only",
                "grade": ref,
                "timing_scope": "Full local ordinary request, with prompt caching off.",
            },
            "candidate": {
                "elapsed_ms": right["elapsed_ms"],
                "positions": right["positions"],
                "route": right["route"],
                "route_kind": "anpm_only"
                if right["accepted"]
                else "inkling_fallback"
                if right["positions"] is not None
                else "bypassed",
                "grade": grade,
                "timing_scope": "Full serving call including any real Inkling fallback.",
            },
        }
        pairs.append(
            {
                "id": row["id"],
                "name": names.get(row["id"], row["id"]),
                "prompt": row["prompt"],
                **arms,
                "diagnosis": right["reason"],
            }
        )
        details = {
            "case_id": row["id"],
            "prompt": row["prompt"],
            "first_answer": left["answer"],
            "second_answer": right["answer"],
            "checks": check,
            "reason": right["reason"],
            "execution_trace": tr["nodes"],
            "bridges": tr["bridges"],
            "assets": {"baseline": left["assets"], "candidate": right["assets"]},
        }
        cases.append(
            {
                "name": row["id"],
                "group": "Held-out study" if mode == "study" else mode,
                "expected": row.get("expected"),
                "predicted": right["route"],
                "correct": grade in ("Passed", "Correct deferral") if mode == "study" else None,
                "outcome": grade,
                "details": details,
            }
        )
        lines.append(
            f"| {names.get(row['id'], row['id'])} | {fmt(left['elapsed_ms'])} | {fmt(right['elapsed_ms'])} | {right['route']} | {grade} |"
        )
    if run["cases"]:
        primary = run["cases"][0]["trace"]
        lines += [
            "",
            f"Primary prompt. **{primary['prompt']}**",
            "",
            "[Primary trace with ordered nodes, edges and operand values](composition-trace.json)",
        ]
        for arm in ("inkling", "anpm"):
            paths = primary[arm]["assets"]
            if paths:
                lines += [
                    "",
                    arm.upper() + " files: " + " · ".join(f"[{Path(p).name}]({p})" for p in paths),
                ]
        metric("Primary direct Inkling", fmt(primary["inkling"]["elapsed_ms"]), primary["prompt"])
        if primary["anpm"]["elapsed_ms"] is not None:
            metric("Primary ANPM enabled", fmt(primary["anpm"]["elapsed_ms"]), primary["anpm"]["route"])
        metric(
            "Bridge edges", len(primary["bridges"]), "Between the two recovered persistent graph records"
        )
    extras = []
    index = asset_index(folder, run)
    if index:
        lines += ["", f"[Compare files from both routes, with sizes and SHA-256 digests]({index})"]
        extras.append(index)
    sensitivity_file = folder / "amount-only-control.json"
    if sensitivity_file.exists():
        sensitivity = json.loads(sensitivity_file.read_text())
        metric(
            "Inkling only, matching one-line answer",
            fmt(sensitivity["elapsed_ms"]),
            f"{sensitivity['answer']} · {sensitivity['positions']} model positions · same primary user prompt",
        )
        lines += [
            "",
            "## Matching the visible output",
            "",
            f"The primary Inkling control produced a monetary amount and its worked equation in {fmt(primary['inkling']['elapsed_ms'])}. "
            f"In a separate direct control we asked for just the amount, using the same user prompt. "
            f"Inkling returned **{sensitivity['answer']}** in **{fmt(sensitivity['elapsed_ms'])}** "
            f"over {sensitivity['positions']} model positions. ANPM returned **{primary['anpm']['answer']}** "
            f"in **{fmt(primary['anpm']['elapsed_ms'])}** over {primary['anpm']['positions']} model positions.",
            "",
            "[Amount-only policy, result and timings](amount-only-control.json)",
        ]
        extras.append(sensitivity_file.name)
    if mode == "study":
        lines += [
            "",
            "The three negative controls grade ANPM's decision to defer. The ordinary model "
            "chose an ordering for the unordered prompt and returned USD 96. That scalar receives no correctness credit. "
            "For the other two controls inspect the actual responses in the case traces.",
        ]
        for artifact, label in (
            ("order-audit.json", "Order ablation on the recovered graphs"),
            ("composition-method.md", "Which node relationships were learned and which were supplied"),
            ("trainer-resume.jsonl", "Independent restart of the training CLI"),
            ("source-audit.json", "Hashes of the reporting release"),
        ):
            if (folder / artifact).exists():
                lines += ["", f"[{label}]({artifact})"]
                extras.append(artifact)
    lines += ["", "## Method", ""] + [f"**{k}.** {v}\n" for k, v in method]
    lines += [
        "## Reproduce in WSL",
        "",
        "Run from /home/david/projects/anpm with a fresh output directory. The default is your growing persistent ANPM. On an already taught journal the trainer returns existing receipts, so repeat runs measure resume behavior. Specify a fresh --store and --journal for a separate first-acquisition replication.",
        "",
        "```bash",
        "bash scripts/launch-path-desktop.sh --server-only",
        f"bash scripts/dev.sh run python scripts/bench-continual-composition.py --mode {mode} --output /tmp/anpm-composition-new",
        "```",
        "",
        "[Raw timings, teacher records, checks and provenance](run.json) · [Environment and input/source digests](environment.json)",
    ]
    if mode == "study":
        lines += [
            "",
            "To reproduce the one-line direct control after running a new study, run the following commands.",
            "",
            "```bash",
            "bash scripts/dev.sh run python scripts/check-money-answer-format.py /tmp/anpm-composition-new",
            "bash scripts/dev.sh run python scripts/moc_curriculum_report.py /tmp/anpm-composition-new",
            "```",
        ]
    sources = (
        ["README.md", "environment.json", "run.json"]
        + (["composition-trace.json"] if run["cases"] else [])
        + extras
    )
    overview_result = f"{sum(bool(row['trace']['anpm']['accepted']) for row in run['cases'])} composed graph answers among {len(run['cases'])} measured prompts."
    if mode == "train":
        restored = sum(bool(l["receipt"].get("reused_job")) for l in lessons)
        overview_result = (
            f"{len(lessons)} finished lessons. {restored} were restored from the durable journal."
        )
    elif direct_only:
        overview_result = f"{len(run['cases'])} ordinary Inkling request. Pathway memory was bypassed."
    manifest = {
        "schema": "anpm.desktop-study.v1",
        "iteration": "continual",
        "title": title,
        "description": "Can the growing ANPM answer an unseen ordered request using two separately taught pathways?",
        "arm_names": ["Inkling only", "Persistent ANPM"],
        "rerun_key": "continual-composition",
        "overview": {
            "purpose": "Inspect separately learned operands and the dependency between two pathways.",
            "baseline": "Direct ordinary Inkling answers the identical user prompt.",
            "candidate": "Try composition in the growing ANPM. Execute ordinary Inkling as a genuine fallback on misses.",
            "method": method[4][1],
            "result": overview_result,
            "limits": method[-1][1],
            "architecture": method[2][1],
        },
        "method": [{"label": k, "value": v} for k, v in method],
        "metrics": metrics,
        "pairs": pairs,
        "cases": cases,
        "sources": sources,
    }
    save_report(folder / "desktop-study.json", manifest)
    (folder / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Regenerate desktop materials from an already completed experiment."
    )
    parser.add_argument("study", type=Path)
    options = parser.parse_args()
    record = json.loads((options.study / "run.json").read_bytes())
    if record.get("status") != "complete":
        parser.error("The archived experiment must be complete.")
    publish(options.study, record)
