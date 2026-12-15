"""Build the WSL desktop study from measured routes, guarded decisions and cross-root traces."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from fractions import Fraction
from runpy import run_path

from inkling import save_report
from moc_context_retail_grade import load_panel
from moc_offer_scope_grade import load_panel as prior_scope


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-context-composition"
PRIOR_REPORT = run_path(str(ROOT / "scripts/report-offer-scope.py"))
ARMS = {"phrase":"Earlier phrase router", "scope":"Previous scope check", "context":"Parent with shared child"}
PANELS = {"fresh":"New retail wording", "prior_scope":"Earlier offer-scope study",
          "prior_public":"Earlier public-binding study", "prior_guards":"Earlier deployment checks"}
OUTCOMES = PRIOR_REPORT["OUTCOME"]


def read(path):
    return json.loads(path.read_bytes())


def words(value):
    return str(value).replace("_", " ")


def metric(label, value, scope):
    return dict(label=label, value=str(value), scope=scope)


def retail_path(row):
    lines = []
    for step in row.get("context_trace", []):
        lines.append(" · ".join(words(step[key]) for key in ("context","status","detail") if step.get(key)))
    for edge in row.get("calls", []):
        lines.append(f"Called {words(edge['role'])} with {words(edge['input_type'])}. "
                     f"The child returns {words(edge['output_type'])}.")
    for node in row.get("node_trace", []):
        op = words(node["operation"])
        refs = ", ".join(str(n) for n in node["operand_nodes"])
        uses = f" using nodes {refs}" if refs else ""
        lines.append(f"{node['node']} · {op}{uses} = {node['output_value']}")
    return "\n".join(lines) or "No child arithmetic ran."


def retail_case(case, arms, section, pair):
    candidate = arms["context"]
    status = candidate["grade"]["outcome"]
    expected = case["expected"]
    details = dict(prompt=case["prompt"], family=words(case["family"]),
                   decision_only_ms=f"{candidate['elapsed_ms']:.3f} ms",
                   child_path=retail_path(candidate))
    for key, title in ARMS.items():
        r = arms[key]
        parts = [OUTCOMES[r["grade"]["outcome"]], r["reason"], r["answer"]]
        details[title] = "\n".join(str(t) for t in parts if t)
    if pair:
        details.update(first_answer=pair["control"]["answer"], second_answer=pair["hybrid"]["answer"])
    purpose = (f"Compute {expected['amount']} {expected['unit']}." if expected else "Defer this request.")
    if rationale := (case.get("reference") or {}).get("rationale"):
        details["reference_reason"] = words(rationale)
    return dict(name=case["id"], group=section, expected=purpose,
                predicted="ANPM answered." if candidate["served"] else "ANPM declined.",
                outcome=OUTCOMES[status], correct=status in ("correct_serve", "correct_deferral"), details=details)


def format_oven(trace):
    out = []
    for path in trace.get("pathways", []):
        out.append(f"Pathway · {words(path['role'])} · {words(path['contract']['operation'])}")
    for node in trace.get("nodes", []):
        out.append(f"{str(node['contract_id'])[:8]} / {node['local_index']} · {words(node['op'])} = {node['value']}")
    for edge in trace.get("edges", []):
        if edge["type"] != "operand":
            out.append(f"Cross-root call · {edge['from'][:8]} to {edge['to'][:8]} · {words(edge['type'])}")
    return "\n".join(out) or "No child node ran."


def build(folder):
    retail = read(folder / "retail/evaluation.json")
    direct = read(folder / "retail/controls.json")
    if direct["evaluation_sha256"] != sha256((folder / "retail/evaluation.json").read_bytes()).hexdigest():
        raise ValueError("Retail timings belong to a different evaluation")
    pairs_by_id = {r["id"]: r for r in direct["rows"]}
    gold = {"fresh":load_panel(), "prior_scope":prior_scope(),
            "prior_public":read(ROOT / "benchmarks/public-binding/holdout-v1.json")["cases"],
            "prior_guards":read(ROOT / "benchmarks/public-binding/deployment-guards-v1.json")["cases"]}
    metrics, cases, pairs = [], [], []
    for split, section in PANELS.items():
        seen = retail["panels"][split]["arms"]
        rows = {key:{r["id"]:r for r in seen[key]["rows"]} for key in ARMS}
        for key, arm_name in ARMS.items():
            s = seen[key]["summary"]
            explain = f"{section}. {arm_name}."
            metrics.extend([
                metric(section+" · "+arm_name+" · eligible answered",
                       f"{s['correct_serves']} / {s['supported_cases']}", explain+" Correct binding, value and unit."),
                metric(section+" · "+arm_name+" · guard errors",
                       f"{s['wrong_acceptances_on_guards']} / {s['guard_cases']}", explain+" Graph answered despite a guard.")])
            if split == "fresh":
                metrics.extend([
                    metric(arm_name+" · fully correct families", f"{s['complete_families']} / {s['families']}",
                           "Every eligible request and guard in the family passed."),
                    metric(arm_name+" · median CPU decision", f"{s['median_decision_and_graph_ms']:.3f} ms",
                           "Includes routing and any executed graph. Excludes the cost of an Inkling fallback.")])
        for c in gold[split]:
            example = {key:rows[key][c["id"]] for key in ARMS}
            pair = pairs_by_id.get(c["id"]) if split == "fresh" else None
            cases.append(retail_case(c, example, section, pair))
            if pair:
                pairs.append(PRIOR_REPORT["timing_arms"](example["context"], pair))
    for row in direct["rows"]:
        metrics.append(metric("Resident gate · "+row["id"], f"{row['gate_median_ms']:.3f} ms median",
                              f"{row['gate_repeats']} requests, {row['gate_p95_ms']:.3f} ms p95. Includes any numerical execution; excludes fallback."))
    positions = retail["training_positions"]
    metrics.append(metric("New retail teaching work", f"{positions:,} Inkling positions",
                          "Sum of prompt and decoded positions from all new teacher calls. Historical learning is excluded."))
    before = retail["panels"]["fresh"]["arms"]["scope"]["summary"]
    after = retail["panels"]["fresh"]["arms"]["context"]["summary"]
    ablated = read(folder / "retail/ablation.json")
    no_new = ablated["fresh_summary"]
    gain = after["correct_serves"] - no_new["correct_serves"]
    explained_guards = sum(bool(r.get("signature")) for r in retail["panels"]["fresh"]["arms"]["context"]["rows"]
                           if r["grade"]["outcome"]=="correct_deferral")
    metrics.extend([
        metric("New parser with inherited teacher evidence", f"{no_new['correct_serves']} / {no_new['supported_cases']}",
               "Post-hoc control. Same parent syntax and same numerical child. The newly acquired scope records were removed."),
        metric("Answers gained from new teacher records", f"{gain} on the 24-case panel",
               f"{1000*gain/positions:.3f} extra correct serves per 1,000 new Inkling positions. This measures marginal teaching yield on this panel."),
        metric("Fresh guards with explicit applicability decisions", f"{explained_guards} / {after['correct_deferrals']}",
               "Remaining guards deferred during input binding. A correct deferral alone does not prove the relationship was understood.")])
    oven = read(folder / "oven/evaluation.json")
    oven_results = add_oven(oven, cases, metrics, pairs)
    add_transfer(folder, cases, metrics)
    result = (f"Retail served {before['correct_serves']} then {after['correct_serves']} of {after['supported_cases']} eligible prices. "
              f"Wrong accepts changed from {before['wrong_acceptances']} to {after['wrong_acceptances']}. {oven_results}")
    overview = dict(
        purpose="Can a parent establish the local facts, then reuse a numerical pathway owned by another context?",
        architecture="Retail checks the requested item, offer scope, exceptions and voucher before invoking percentage change. "
                     "An oven display can supply a labelled reading to the shared temperature-conversion pathway.",
        baseline="The retail panels compare the older phrase router, the previous scope check and the new parent. "
                 "On selected prompts, an independent Inkling request provides an end-to-end timing control.",
        candidate="A dendrite is the persisted, typed connection from the parent to an admitted child. The child receives bound inputs. "
                  "A failed check or missing child leaves the request for Inkling.",
        method="Nine new eligible requests and fifteen guards share prices and rates within eight groups. "
               "Every accepted retail trace is executed and its arithmetic checked. "
               "The oven panel varies digital readings, directions and evidence quality.",
        result=result,
        limits="The fresh cases are hand-written and correlated within families. Retail prices use a bounded English grammar. "
               "Oven trials use prepared digital-display images. Timed pairs are individual observations. "
               "Inkling position counts measure model traffic. Operation-level NCAR is unmeasured.")
    files = ["README.md", "retail/evaluation.json", "retail/controls.json", "retail/qualification.json",
             "retail/candidate-seal.json", "retail/ablation.json", "retail/overlap.json", "oven/evaluation.json", "oven/link-C.json", "oven/link-F.json",
             "retail/identity.json", "protocol.md", "retail/independent-findings.md", "retail/independent-audit.json", "retail/transfer.json", "oven/transfer.json", "oven/perception-audit.json", "oven/publication.json"]
    return dict(schema="anpm.desktop-study.v1", iteration="context-roots",
                title="When can one context call another?", description=overview["purpose"],
                overview=overview, arm_names=["Inkling control","ANPM enabled"], metrics=metrics,
                method=[{"label":k.capitalize(),"value":v} for k,v in overview.items()],
                cases=cases, pairs=pairs, sources=[f for f in files if (folder/f).is_file()])


def add_oven(data, cases, metrics, pairs):
    gold = {r["id"]:r for r in read(ROOT / "benchmarks/context-roots/oven-holdout-v1.json")["cases"]}
    rows = data["cases"]
    if len(rows) != len(gold) or {r["id"] for r in rows} != set(gold):
        raise ValueError("Missing or duplicated oven evidence")
    counts = Counter()
    for row in rows:
        item = gold[row["id"]]
        supported = item["expected"] != "defer"
        served = row["route_kind"] == "anpm_evidence"
        trace = row.get("context_trace") or {}
        if row["prompt"] != item["prompt"] or str(row["expected"]) != item["expected"]:
            raise ValueError("Oven input or reference changed")
        if row["route_kind"] not in {"anpm_evidence","fallback"}:
            raise ValueError("Unexpected oven route")
        positions = row["prompt_rows"] + row["decode_rows"]
        if served != (positions == 0):
            raise ValueError("Oven route and model positions disagree")
        if supported:
            ok = served and str(trace.get("result")) == item["expected"] and bool(row["answer"])
        else:
            ok = not served
        if bool(ok) != row["passed"]:
            raise ValueError("Oven grade differs from evaluation")
        counts["supported"] += supported
        counts["guard"] += not supported
        counts["correct_serve"] += int(supported and ok)
        counts["guard_error"] += int(not supported and not ok)
        grade = ("Correct graph answer" if ok and served else "Correct deferral" if ok
                 else "Wrong graph answer" if served else "Missed supported request")
        described = ("The linked graph returned "+row["answer"] if served else "The parent declined the child call.")
        details = dict(prompt=row["prompt"], reference_image=row["image"] or "No image supplied",
                       route_reason=row["reason"], executed_nodes=format_oven(trace),
                       elapsed_ms=row["elapsed_ms"], inputs=trace.get("bindings") or {})
        if control := row.get("control"):
            direct_positions = control.get("positions", (control.get("prompt_rows", 0) + control.get("decode_rows", 0)))
            if direct_positions <= 0:
                raise ValueError("Oven control needs an observed model call")
            details["first_answer"] = control["answer"]
            control_grade = control["visible_target_correct"]
            control_grade = "Expected temperature present" if control_grade else (
                "Expected temperature missing" if control_grade is False else "Model answer ungraded")
            details["second_answer"] = row["answer"]
            # An unexecuted deferral has no matched full hybrid latency.
            positions = row.get("positions", row.get("prompt_rows", 0) + row.get("decode_rows", 0))
            if served or positions:
                pairs.append(dict(id=row["id"], name=row["prompt"], prompt=row["prompt"],
                    baseline=dict(route_kind="inkling_only", elapsed_ms=control["elapsed_ms"],
                                  positions=direct_positions, grade=control_grade,
                                  timing_scope="Ordinary Inkling with matched OCR evidence"),
                    candidate=dict(route_kind="anpm_only" if served else "fallback",
                                   elapsed_ms=row["elapsed_ms"], positions=positions, grade=grade, reason=row["reason"],
                                   timing_scope="Oven request including OCR and any model fallback")))
        cases.append(dict(name=row["id"], group="Oven display and temperature", expected=(item["expected"]+" °"+item["target"]
                          if supported else "Defer the conversion."), predicted=described, outcome=grade, correct=ok, details=details))
    metrics.extend([metric("Oven · eligible settings answered",f"{counts['correct_serve']} / {counts['supported']}",
                           "The stored numerical result equals the independently specified setting in the requested unit."),
                    metric("Oven · guard errors",f"{counts['guard_error']} / {counts['guard']}",
                           "A nested graph answered with missing, ambiguous or conflicting evidence.")])
    return (f"The oven graph returned {counts['correct_serve']} of {counts['supported']} settings, "
            f"with {counts['guard_error']} wrong accepts on {counts['guard']} guards.")


def add_transfer(folder, cases, metrics):
    for domain in ("retail", "oven"):
        data = read(folder / domain / "transfer.json")
        counts = Counter()
        for row in data["rows"]:
            expected = row["expected"]
            result = row["result"]
            served = row["route"] == "ANPM only"
            value = (Fraction(result["answer"].split()[0]) if domain == "retail"
                     else Fraction(result["trace"]["result"])) if served else None
            correct = (value is None if expected is None else value == Fraction(expected))
            supported = expected is not None
            counts["supported"] += supported
            counts["guard"] += not supported
            counts["correct_serve"] += bool(served and correct)
            counts["wrong_accept"] += bool(served and not correct)
            detail = dict(prompt=row["prompt"], decision_reason=result["reason"],
                          decision_time=f"{row['elapsed_ms']:.3f} ms", answer=result["answer"],
                          pathway=retail_path(result) if domain == "retail" else format_oven(result["trace"]))
            if "file" in row:
                detail["source_image"] = row["file"]
            cases.append(dict(name=row["id"], group="Second evaluator · "+domain,
                              expected=str(expected) if supported else "Defer.", predicted=row["route"],
                              outcome=row["outcome"].capitalize(), correct=correct, details=detail))
        metrics.append(metric("Second evaluator · "+domain+" eligible answered",
                              f"{counts['correct_serve']} / {counts['supported']}", "Further sealed transfer panel, scored separately."))
        metrics.append(metric("Second evaluator · "+domain+" wrong accepts", counts["wrong_accept"],
                              f"Across {counts['supported']} eligible requests and {counts['guard']} guards."))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("study", nargs="?", type=Path, default=STUDY)
    folder = parser.parse_args().study
    save_report(folder / "desktop-study.json", build(folder))
