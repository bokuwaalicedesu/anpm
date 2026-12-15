"""Publish the completed, paired Inkling and RAM graph study for the desktop viewer."""
import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import statistics

from inkling import save_report

TITLE = "Inkling versus the learned RAM graph"
PANELS = ("known", "fresh")


def require(valid, message):
    if not valid:
        raise ValueError(message)


def sum_arm(rows, arm, field):
    return sum(row[arm][field] for row in rows)


def validate(data):
    require(data.get("schema") == "anpm.ram-pathway-trial.v1" and data.get("status") == "complete",
            "Publication requires a completed RAM trial.")
    for panel in PANELS:
        cases = [c for c in data["cases"] if c["panel"] == panel]
        require(len(cases) == 12 and sum(c["expected"] is not None for c in cases) == 6,
                f"Expected six eligible and six control requests in the {panel} panel.")
    rows = data["cases"]
    require(len(rows) == 24 and len({c["id"] for c in rows}) == 24, "Expected 24 distinct paired requests.")
    primers = data["primers"]
    require(len(primers) == 3 and data["rows_recovered"] == 3, "Expected three recovered teaching records.")
    for p in primers:
        require(p["sample"]["route"] == "inkling" and p["sample"]["admission"]["decision"] == "admitted",
                "Teacher execution or validation is missing.")
    for c in rows:
        direct, hybrid, checks = c["direct"], c["hybrid"], c["native_checks"]
        require(direct["route"] == "inkling" and hybrid["route"] in ("moc", "inkling"), "Unexpected route.")
        require(checks["ordinary"]["cache_n"] == 0, "Direct prefill used cached tokens.")
        for arm in (direct, hybrid):
            require(arm["elapsed_ms"] > 0 and math.isfinite(arm["elapsed_ms"]) and
                    arm["positions"] == arm["prompt_rows"] + arm["decode_rows"], "Incomplete arm counters.")
        if hybrid["route"] == "moc":
            require(hybrid["positions"] == 0 and hybrid["admission"]["decision"] == "hit", "Invalid graph hit.")
        else:
            require(checks["fallback"]["cache_n"] == 0 and all(
                checks["ordinary"][k] == checks["fallback"][k] for k in ("prompt_ids_sha256", "rendered_sha256")),
                "Inkling and fallback prompt fingerprints differ.")


def stats(data):
    rows = data["cases"]
    hits = [c for c in rows if c["expected"] and c["hybrid"]["route"] == "moc" and c["route_check"]]
    primers = [p["sample"] for p in data["primers"]]
    return {
        "hits": hits, "panels": {panel: [r for r in rows if r["panel"] == panel] for panel in PANELS},
        "prep_positions": sum(c["positions"] for c in primers),
        "prep_seconds": sum(c["elapsed_ms"] for c in primers) / 1000,
        "positions": [sum_arm(rows, arm, "positions") for arm in ("direct", "hybrid")],
        "seconds": [sum_arm(rows, arm, "elapsed_ms") / 1000 for arm in ("direct", "hybrid")],
        "hit_ms": [statistics.median(c[arm]["elapsed_ms"] for c in hits) if hits else None
                   for arm in ("direct", "hybrid")],
    }


def elapsed(ms):
    if ms is None:
        return "No observations"
    return f"{ms / 1000:.3f} s" if ms >= 1000 else f"{ms:.3f} ms"


def grade(value):
    return {True: "Value + unit OK", False: "Value/unit failed", None: "Text ungraded"}[value]


def format_case(c):
    gold, direct, hybrid = c["expected"], c["direct"], c["hybrid"]
    hit = hybrid["route"] == "moc"
    if hit:
        outcome = "False graph acceptance" if not gold else (
            "Correct graph answer" if c["route_check"] else "Incorrect graph answer")
    else:
        outcome = "Eligible request deferred" if gold else "Correct fallback"
    destination = "ANPM graph" if hit else "Inkling fallback"
    if gold:
        op_name = {"amount_lost": "Loss", "remaining": "Left", "increased_final": "After increase"}[gold["operation"]]
        heading = f"{op_name} · {gold['base']} {gold['unit']} at {gold['rate']}%"
    else:
        heading = c.get("reason") or c["prompt"]
    name = f"{c['panel'].title()} {c['id']} · {heading}"
    graph = hybrid.get("compiled_graph", {})
    fields = {
        "prompt": c["prompt"], "expected_arguments": gold, "actual_arguments": hybrid.get("bindings"),
        "first_answer": direct.get("answer") or "", "second_answer": hybrid.get("answer") or "",
        "second_admission": hybrid.get("admission"), "executed_program": [n["op"] for n in graph.get("nodes", [])],
        "second_native_checks": c["native_checks"].get("fallback"), "first_visible_value": grade(c["direct_surface_grade"]),
        "second_visible_value": grade(c["hybrid_surface_grade"]), "control_rationale": c.get("reason"),
    }
    result = {"name": c["id"], "group": f"{c['panel'].title()} · {'eligible' if gold else 'control'}",
              "expected": f"{gold['operation'].replace('_',' ')} · {c['expected_value']} {gold['unit']}" if gold else "Fall back to Inkling",
              "predicted": destination, "outcome": outcome, "correct": c["route_check"], "details": fields}
    def arm(sample, route, verdict):
        return {"elapsed_ms": sample["elapsed_ms"], "positions": sample["positions"], "route": route, "grade": verdict}
    pair = {"name": name, "id": c["id"], "prompt": c["prompt"],
            "baseline": arm(direct, "Inkling", grade(c["direct_surface_grade"])),
            "candidate": arm(hybrid, destination, "Exact graph pass" if hit and c["route_check"] else (
                "Graph check failed" if hit else grade(c["hybrid_surface_grade"]) if gold else "Correct fallback"))}
    return result, pair


def publish(data, raw_hash):
    validate(data)
    s = stats(data)
    rows, hits, sums = data["cases"], s["hits"], s["positions"]
    elapsed_s = s["seconds"]
    initial, final, recovered = data["initial"], data["primers"][-1]["memory"], data["recovered"]
    metrics = []
    def metric(label, value, scope):
        metrics.append({"label": label, "value": value, "scope": scope})
    for panel, cases in s["panels"].items():
        eligible = [r for r in cases if r["expected"]]
        controls = [r for r in cases if not r["expected"]]
        exact = sum(r["route_check"] for r in eligible)
        false_hits = sum(r["hybrid"]["route"] == "moc" for r in controls)
        metric(f"{panel.title()} · correct graph answers", f"{exact}/{len(eligible)}",
               "Requires the correct input bindings, a verified computation and the correct displayed number and unit.")
        metric(f"{panel.title()} · false accepts", f"{false_hits}/{len(controls)}",
               "Every control should defer. The text Inkling generates on controls was not graded.")
        mp = [sum_arm(cases, a, "positions") for a in ("direct","hybrid")]
        metric(f"{panel.title()} · positions", f"{mp[0]:,} → {mp[1]:,}", "Prefill and generated positions across every case in this panel.")
    n_fallback = sum(r["hybrid"]["route"] == "inkling" for r in rows)
    eligible = [c for c in rows if c["expected"]]
    metric("Inkling fallbacks", f"{n_fallback}/{len(rows)}",
           f"{sum(c['hybrid']['route'] == 'inkling' for c in eligible)} eligible misses. The other fallbacks came from controls.")
    visible = [sum(c[k] is True for c in eligible) for k in ("direct_surface_grade", "hybrid_surface_grade")]
    metric("Visible answer · eligible requests", f"{visible[0]}/{len(eligible)} → {visible[1]}/{len(eligible)}",
           "Checks the first visible number and unit after either route. An equation or explanation alone does not pass this formatting check.")
    metric("All 24 · positions", f"{sums[0]:,} → {sums[1]:,}", f"{100 * (1 - sums[1] / sums[0]):.2f}% fewer model-evaluated token positions, including fallbacks and controls. Excludes primers. FLOPs were not collected.")
    metric("All 24 · request time", f"{elapsed_s[0]:.2f} s → {elapsed_s[1]:.2f} s",
           "Sum of wall times across the 24 paired requests, excluding startup and teaching.")
    metric("Correct graph hits · median", " → ".join(elapsed(t) for t in s["hit_ms"]),
           f"Median for the same {len(hits)} requests per arm. Each request has one sample per arm.")
    metric("First encounters · teacher cost", f"{s['prep_seconds']:.2f} s · {s['prep_positions']:,} positions",
           "Three ordinary Inkling generations, validation, compilation and durable writes. The timer includes the complete requests.")
    metric("Hybrid including teaching", f"{s['seconds'][1]+s['prep_seconds']:.2f} s · {sums[1]+s['prep_positions']:,} positions",
           f"One-time cost plus all 24 hybrid requests. Direct evaluation alone took {s['seconds'][0]:.2f} s and {sums[0]:,} positions. Excludes process start and restart.")
    metric("Learned RAM · empty → learned", f"{initial['resident_bytes']:,} → {final['resident_bytes']:,} B",
           f"Store-owned Python heap ledger. Increase of {final['resident_bytes'] - initial['resident_bytes']:,} bytes. Excludes model, router code, shared runtime and transient evaluation.")
    metric("Nodes and operand connections", f"{final['graph_nodes']} nodes · {final['graph_edges']} edges",
           f"{final['resident_records']} persisted numerical graphs, one per admitted operation.")
    fields = {
        "contract": "Operation identity, argument schema, and compatibility information.",
        "program": "Space for a separate instruction list. These three graphs encode instructions in their nodes.",
        "provenance": "Teacher equation, request identity and validation evidence.",
        "nodes": "Packed node opcodes and output indices, including the Python bytes-object headers.",
        "edges": "Packed input references in operand order, including the Python bytes-object headers.",
        "index_and_bookkeeping": "RAM index, keys, records, lock and bookkeeping containers.",
    }
    for key, value in final["breakdown"].items():
        metric("RAM · " + key.replace("_", " "), f"{value:,} B", fields.get(key, "Reported store-owned RAM component."))
    metric("SSD checkpoint", f"{final['checkpoint_bytes']:,} B", "Sum of checkpoint file lengths with an acknowledged durable write per admission. Filesystem block allocation is separate.")
    metric("After abrupt process exit", f"{data['rows_recovered']}/{len(data['primers'])} records",
           f"Independent parent process restored {recovered['resident_bytes']:,} store-owned bytes. Recovered records compared equal to the three acknowledged records.")
    metric("Teacher process RSS", f"{initial['process_rss_bytes']:,} → {final['process_rss_bytes']:,} B",
           "Whole Python teacher harness process before and after learning, including its interpreter and allocations. llama.cpp runs separately.")
    overview = {
        "purpose":"After three examples learned from Inkling, which percentage requests can the RAM graph answer using new inputs, and how does their cost compare?",
        "architecture":"A deterministic language binder identifies the starting value, percentage and requested quantity. A hit traverses the stored arithmetic graph. A miss runs the ordinary Inkling model.",
        "baseline":"The local, resident Inkling 2 Mini model answers every request with a fresh prompt evaluation.",
        "candidate":"Three teaching requests created validated arithmetic graphs. A separate process reopened the checkpoint and used the resident records to serve requests.",
        "method":"Two panels of 12 requests. Each has six eligible prompts and six controls. Each prompt ran directly through Inkling first, then through the hybrid engine. The records remained fixed during evaluation.",
        "result":f"The graph answered {len(hits)} eligible requests exactly. {n_fallback} of 24 requests went to Inkling. The store grew from {initial['resident_bytes']:,} to {final['resident_bytes']:,} bytes.",
        "limits":"Each prompt has one timing per arm in a fixed order. Arithmetic comes from verified visible teacher equations. These results measure symbolic reuse, wall time and evaluated token positions. They cannot establish hidden activation reuse or a FLOP avoidance rate.",
    }
    env = data["environment"]
    method = [
        ("Teaching and restart","Three operation-specific public primers ran from an empty store. The teaching worker called os._exit(0) after the last durable acknowledgement. Its parent reopened the checkpoint and compared all recovered records."),
        ("Graph admission","Lift the teacher's visible equation into an operand graph. Validate the expression for all admissible arguments with a symbolic polynomial check before admission."),
        ("Serving","The direct arm always uses Inkling. The hybrid arm has three fixed graphs loaded in RAM. An unfamiliar or ambiguous binding defers to Inkling. Evaluation checks that no stored graph changed."),
        ("Scoring","A correct graph answer requires graph routing, exact operation and bound arguments, an exact independently calculated value, and a matching leading number/unit in the visible answer. On a control we grade only deferral. Teacher and fallback surface grades check the leading number and unit."),
        ("Output-token budget", "Ordinary runs reaching their output-token limit: " + (", ".join(c["id"] for c in rows if c["native_checks"]["ordinary"]["finish_reason"] == "limit") or "none") + ". Eligible prompts with no visible answer fail the surface check. Controls are graded solely on whether the graph deferred."),
        ("Timing and counters","Same prompt and policy per fallback pair, verified through rendered-text and token-ID hashes. No reused prefix tokens. One direct call followed by one hybrid call for each input. Positions sum native prompt and decode rows."),
        ("Memory boundary","Store-owned memory sums measured Python container, record and bytes-object sizes. Files on disk and whole-process RSS have separate counters. Each recorded graph owns its nodes and operand references."),
        ("Environment", f"{env['cpu']} · {env['gpu']} · {env['kernel']} · Python {env['python']} · llama.cpp {env['server']['build_info']} · context {env['server_context']} · {Path(env['model']).name}"),
        ("Measured code", "The runtime archive records six source hashes at the start of the GPU run. The measured moc_ram.py and moc_admission.py modules for the published run are preserved under benchmarks/frozen/ram-pathway-trial. The GPU timings refer to those source revisions."),
        ("Raw trace SHA-256", raw_hash),
    ]
    case_details = [format_case(c) for c in rows]
    study = {"schema":"anpm.desktop-study.v1","iteration":"ram-pathways","title":TITLE,"description":overview["purpose"],
             "overview":overview,"arm_names":["Direct Inkling","ANPM enabled"],"metrics":metrics,
             "method":[{"label":a,"value":b} for a,b in method],"cases":[r for r,_ in case_details],
             "pairs":[p for _,p in case_details],"sources":["report.md"]}
    return study


def add_parity(study, parity, data):
    recorded = {c["id"]: c["hybrid"]["route"] for c in data["cases"]}
    tested = parity["cases"]
    require(len(tested) == len(recorded) and {c["id"] for c in tested} == set(recorded)
            and all(c["same_behavior"] and c["fallback_calls"] == int(recorded[c["id"]] == "inkling") for c in tested),
            "The supplied parity record does not reproduce the measured routes.")
    memory = parity["memory"]
    require(memory["resident_records"] == data["rows_recovered"] and memory["pending_records"] == 0,
            "The supplied parity record did not recover every learned graph.")
    study["method"].append({
        "label": "Current storage implementation",
        "value": f"The CPU-only recovery check restored {memory['resident_records']} of {data['rows_recovered']} records and reproduced all {len(tested)} serving decisions. A stub observed each fallback boundary. The supplemental test made no GPU timing measurements."
    })


def markdown(study, data, runtime_path, output, parity_path=None):
    text = [f"# {TITLE}", "", study["overview"]["purpose"], "", study["overview"]["result"], "",
            "## What was measured", "", "| Measure | Result | Scope |", "| --- | --- | --- |"]
    for m in study["metrics"]:
        text.append(f"| {m['label']} | {m['value']} | {m['scope']} |")
    text.extend(["","## Paired timings","","| Case | Direct Inkling | ANPM enabled | Answered by | Hybrid grade | Positions, direct / hybrid |",
                 "| --- | ---: | ---: | --- | --- | ---: |"])
    for p in study["pairs"]:
        a,b = p["baseline"],p["candidate"]
        text.append(f"| {p['id']} | {elapsed(a['elapsed_ms'])} | {elapsed(b['elapsed_ms'])} | {b['route']} | {b['grade']} | {a['positions']} / {b['positions']} |")
    text.extend(["", "## How to interpret the comparison", "", study["overview"]["limits"]])
    for step in study["method"]:
        text.extend(["",f"**{step['label']}**  ",step["value"]])
    root = Path(__file__).resolve().parents[1]
    frozen = root / "benchmarks/frozen/ram-pathway-trial"
    frozen_modules = ("moc_admission.py", "moc_ram.py")
    pins_match = all(sha256((frozen / module).read_bytes()).hexdigest() == data["source_sha256"]["scripts/" + module]
                     for module in frozen_modules)
    links = [f"[{m}]({os.path.relpath(frozen / m, output)})" for m in frozen_modules]
    if pins_match:
        text.extend(["", "Archived versions of the two storage modules match the measured source hashes. " + " · ".join(links)])
    relative = Path(os.path.relpath(runtime_path, output))
    if parity_path is not None:
        script = os.path.relpath(root / "scripts/check-recovered-pathways.py", output)
        record = os.path.relpath(parity_path, output)
        text.extend(["", f"[Recovery and route parity script]({script}) · [Current-store parity results]({record})"])
    text.extend(["", "## Reproduce in WSL", "", "Run from the ANPM checkout with the pinned local Inkling server available. The temporary checkout isolates the experiment.", "", "```bash",
                 'trial=$(mktemp -d)', 'cp -a . "$trial/checkout"', 'cd "$trial/checkout"'])
    if pins_match:
        text.append('cp benchmarks/frozen/ram-pathway-trial/{moc_admission.py,moc_ram.py} scripts/')
    text.extend(['bash scripts/dev.sh run python scripts/bench-ram-pathways.py --output "$trial/run"',
                 'bash scripts/dev.sh run python scripts/report-ram-pathways.py --runtime "$trial/run/runtime.json" --output "$trial/study"', "```",
                 "", f"Collected {data['started_utc']} to {data['finished_utc']}. [Raw paired traces]({relative}) · [Learned graphs]({relative.parent}/learned-graph.json)", ""])
    return "\n".join(text)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runtime", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    source = args.runtime.read_bytes()
    data = json.loads(source)
    study = publish(data, sha256(source).hexdigest())
    parity_path = args.runtime.resolve().with_name("storage-parity.json")
    if parity_path.exists():
        add_parity(study, json.loads(parity_path.read_bytes()), data)
    else:
        parity_path = None
    args.output.mkdir(parents=True, exist_ok=True)
    report = markdown(study, data, args.runtime.resolve(), args.output.resolve(), parity_path)
    (args.output / "report.md").write_text(report, encoding="utf-8")
    save_report(args.output / "desktop-study.json", study)
    print(study["overview"]["result"])


if __name__ == "__main__":
    main()
