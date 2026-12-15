"""Build the desktop experiment view from paired scores, sealed evaluation and a live trace."""
import argparse
import json
from pathlib import Path

LOCK_SHA = "e07292b9877bdf580b3171cfe8cb4bb39e92b193da4ee9aad030540871c64d71"


def labels(values):
    return ", ".join(values) or "∅ (abstain)"


def manifest(folder):
    dev, audit, live, fit = (json.loads((folder / name).read_bytes())
                             for name in ("development.json", "independent.json", "live.json", "fit.json"))
    baseline, candidate = (audit["runs"][name] for name in ("baseline", "candidate"))
    costs = dev["resources"]
    for key, obs in (("baseline", baseline), ("candidate", candidate)):
        if obs["model_sha256"] != costs[key]["model_sha256"]:
            raise ValueError(f"Model identity differs between reports for {key}")
    if audit["fixture_sha256"] != LOCK_SHA or live["task_facets"]["model_sha256"] != candidate["model_sha256"]:
        raise ValueError("Independent fixture or live model differs from study")
    metrics, cases, methods = [], [], []

    def metric(label, value, scope):
        metrics.append(dict(label=label, value=value, scope=scope))

    def paired(label, before, after, n, scope):
        metric(label, f"{before}/{n} → {after}/{n}", scope)

    def method(label, value):
        methods.append(dict(label=label, value=value))

    summary = dev["summary"]
    paired("Known compound requests", summary["targets"]["baseline"], summary["targets"]["candidate"],
           summary["targets"]["n"], "Six prior misses, used as development targets.")
    for label, group, scope in (("Independent compound requests", "primary", "Primary endpoint. Sealed before tuning."),
                                ("Independent controls and requests", None, "All four groups, including the primary six.")):
        a, b = ((r["groups"][group] if group else r["overall"]) for r in (baseline, candidate))
        paired(label, a["exact"], b["exact"], b["total"], scope)
    for key, label in (("original", "Original panel"), ("followup", "Follow-up panel")):
        s = summary[key]
        paired(label, s["baseline"], s["candidate"], s["n"], "Previously inspected prompts."
               + (" Includes the six development targets." if key == "followup" else ""))
    for key, label, unit, scope in (
            ("warm_median_us", "Warm observer median", "µs", "Paired CPU calls. Includes evidence construction."),
            ("warm_p95_us", "Warm observer p95", "µs", "Whole request description on the same 46 prompts."),
            ("serialized_bytes", "Model bank on disk", "B", "Serialized vocabulary, weights and model metadata."),
            ("python_retained_bytes", "Loaded observer allocation", "B", "Traced Python bytes after loading from an existing buffer.")):
        values = [costs[k][key] for k in ("baseline", "candidate")]
        formatted = [f"{v:,.1f}" if unit == "µs" else f"{v:,}" for v in values]
        metric(label, " → ".join(formatted) + " " + unit, scope)
    metric("Teacher execution", f'{live["prompt_rows"]} prefill + {live["decode_rows"]} decode',
           "Measured model positions on the live temperature conversion. Ordinary Inkling answered.")

    def known_case(r):
        return {"name": r["id"], "group": "Six known compounds" if r["target"] else r["group"].title() + " panel",
                "expected": r["expected"], "predicted": r["predicted"]["candidate"],
                "correct": r["exact"]["candidate"],
                "details": {"prompt": r["prompt"], "previous": labels(r["predicted"]["baseline"]),
                            "previous_exact": r["exact"]["baseline"], "family": r["family"],
                            "spans": r["spans"], "scores": r["scores"]}}

    cases.extend(known_case(r) for r in dev["cases"] if r["target"])
    old_cases = {r["id"]: r for r in baseline["cases"]}
    for r in sorted(candidate["cases"], key=lambda r: r["group"] != "primary"):
        old = old_cases[r["id"]]
        cases.append({"name": r["id"], "group": "Independent " + r["group"], "expected": r["expected"],
                      "predicted": r["predicted"], "correct": r["exact"],
                      "details": {"prompt": r["text"], "family": r["family"], "previous": labels(old["predicted"]),
                                  "previous_exact": old["exact"], "missing": r["missing"], "extra": r["extra"]}})
    cases.extend(known_case(r) for r in dev["cases"] if not r["target"])
    method("Question", "Can a lightweight observer identify all the tasks a user requested in one prompt?")
    trained = fit["attempts"][-1]
    if trained["model_sha256"] != candidate["model_sha256"]:
        raise ValueError("Training and scored banks differ")
    method("Training", f'Offline supervised fit on {trained["examples"]} labelled examples. '
           f'Six logistic heads, {trained["weights_bytes"]:,} int8 weight bytes. Threshold {fit["method"]["threshold"]}. '
           "Classify bounded clauses and take the union of accepted actions.")
    method("Scoring", "Exact equality of unordered task sets. Any missing or extra label fails the entire case.")
    method("Development panels", "30 original plus 16 follow-up cases. Six multi-task follow-up cases are explicit targets.")
    method("Independent evaluation", f'24 author-labelled English prompts, with six in each group. Sealed {audit["locked_utc"]}. '
           f'The candidate was frozen before scoring the primary six. One negative shares a teaching feature vector. See independent.json for the sensitivity analysis. Fixture SHA-256 {LOCK_SHA}.')
    method("Model comparison", f'Mixed v1 {baseline["model_sha256"]}. Span observer {candidate["model_sha256"]}.')
    method("Timing", f'{costs["candidate"]["calls"]:,} calls per observer on the development panels. '
           + dev["resource_method"]["order"] + " " + dev["resource_method"]["latency"])
    method("Memory", dev["resource_method"]["memory"])
    env = dev["environment"]
    method("Environment", f'{env["cpu"]}. Python {env["python"]}, kernel {env["kernel"]}.')
    method("Live check", f'The desktop request path used an empty isolated admission store. '
           f'Inkling answered the temperature conversion in {live["elapsed_ms"]:,.1f} ms. '
           f'The observer predicted {labels(live["task_facets"]["facets"])}.')
    method("Interpretation", "Task recognition is scored here. Executing a composition requires compatible, validated pathways. "
           "One live teacher run checks the boundary. This experiment establishes no end-to-end speedup.")
    return {"schema": "anpm.desktop-study.v1", "title": "Compound task recognition",
            "description": "Mixed v1 → span observer. Compare the six known failures with an independently sealed evaluation.",
            "metrics": metrics, "cases": cases, "method": methods,
            "sources": ["README.md", "development.json", "independent.json", "fit.json", "live.json"]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("study", type=Path)
    folder = ap.parse_args().study
    (folder / "desktop-study.json").write_text(json.dumps(manifest(folder), ensure_ascii=False, indent=2) + "\n")
