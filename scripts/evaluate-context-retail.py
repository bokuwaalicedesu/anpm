"""Run and audit the sealed context-composition retail router against two earlier routers."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from fractions import Fraction
from pathlib import Path
from runpy import run_path
from statistics import median
from shutil import copyfile

from moc_ram import RamAdmissions
from moc_retail_subcall import parent_for, prepare, reviewed_trial

from moc_context_retail_grade import grade, load_panel, summarize
from moc_curriculum import write_durable
from moc_offer_scope_grade import load_panel as prior_scope
from moc_public_binding_grade import load_panel as prior_public, summarize as summarize_bindings


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-context-composition/retail"
OLD = run_path(str(ROOT / "scripts/bench-offer-scope.py"))
AUDIT = run_path(str(ROOT / "scripts/verify-offer-scope-study.py"))
COMPARE = run_path(str(ROOT / "scripts/audit-binding-split.py"))["compare"]
OLD_SCOPE = ROOT / "docs/experiments/2026-12-07-offer-scope"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def panels():
    guards = ROOT / "benchmarks/public-binding/deployment-guards-v1.json"
    if digest(guards) != "f8c1e3a0c8afb9339ba4edb8d3292fba29ce3fb022a67b788daf65b641b30e94":
        raise ValueError("Historical guards changed")
    return {"fresh": load_panel(), "prior_scope": prior_scope(),
            "prior_public": prior_public(), "prior_guards": read(guards)["cases"]}


def aggregate(panel, cases, rows, positions):
    grades = [r["grade"] for r in rows]
    for case, row in zip(cases, rows, strict=True):
        AUDIT["score"](case, row)
    if panel in {"fresh", "prior_scope"}:
        out = summarize(cases, grades, positions)
    else:
        out = summarize_bindings(grades, positions)
    return dict(**out, median_decision_and_graph_ms=median(r["elapsed_ms"] for r in rows))


def old_arms(study):
    models, store = OLD["models"](OLD_SCOPE)
    result = {"old_scope_seal_sha256": digest(OLD_SCOPE / "seal.json"), "panels": {}}
    for name, cases in panels().items():
        arms = {}
        for label, method in (("phrase", "previous"), ("scope", "learned")):
            rows = [OLD["apply"](c, method, models[method], store) for c in cases]
            arms[label] = dict(rows=rows, summary=aggregate(name, cases, rows, 0))
        result["panels"][name] = dict(arms=arms)
    # Check the original 24 scope decisions and the prior public-binding decisions
    # against the published scores before comparing either router on fresh cases.
    published = read(OLD_SCOPE / "evaluation.json")
    for label, method in (("phrase", "previous"), ("scope", "learned")):
        for name, reference in (
                ("prior_scope", published["arms"][method]["rows"]),
                ("prior_public", published["regression"][method]),
                ("prior_guards", published["regression"][method])):
            by_id = {r["id"]: r for r in reference}
            for row in result["panels"][name]["arms"][label]["rows"]:
                old = by_id[row["id"]]
                if row["answer"] != old["answer"] or row["grade"] != old["grade"]:
                    raise ValueError(f"Historical {label} decision changed for {row['id']}")
    write_durable(study / "historical-arms.json", result)
    return result


def split_audit(study):
    data = ROOT / "benchmarks"
    inputs = [data / name for name in ("context-composition/retail-train-v1.json",
              "offer-scope/train-v1.json", "offer-scope/holdout-v1.json",
              "public-binding/train-v1.json", "public-binding/holdout-v1.json",
              "public-binding/deployment-guards-v1.json")]
    by_source = []
    cases = load_panel()
    for path in inputs:
        source = read(path)
        other = source.get("examples", source.get("cases"))
        matches = [dict(fresh_id=c["id"], other_id=s["id"], **COMPARE(s["prompt"], c["prompt"]))
                   for c in cases for s in other]
        nearest = [max((m for m in matches if m["fresh_id"] == c["id"]),
                       key=lambda m: m["bigram_jaccard"]) for c in cases]
        by_source.append(dict(source=str(path.relative_to(ROOT)), sha256=digest(path),
            cross_pairs=len(matches), normalized_exact=sum(m["normalized_exact"] for m in matches),
            number_masked_exact=sum(m["number_masked_exact"] for m in matches),
            max_masked_bigram_jaccard=max(m["bigram_jaccard"] for m in matches),
            fresh_prompts_at_or_above_half=sum(m["bigram_jaccard"] >= 0.5 for m in nearest),
            nearest=nearest))
    result = dict(method="Lowercase, normalize whitespace and mask numeric spans. Compare adjacent-word "
                         "bigram sets with Jaccard similarity. A zero exact overlap does not imply new semantics.",
                  fresh_sha256=digest(data / "context-roots/retail-holdout-v1.json"), sources=by_source)
    write_durable(study / "overlap.json", result)
    return result


def teacher_cost(study):
    training = ROOT / "benchmarks/context-composition/retail-train-v1.json"
    identity = read(study / "identity.json")
    if identity["train_sha256"] != digest(training):
        raise ValueError("Teacher used a different lesson file")
    observations = [read(p) for p in sorted((study / "observations").glob("*.json"))]
    sources = {c["id"]: c for c in read(training)["examples"]}
    if ({r["case_id"] for r in observations} != set(sources) or len(observations) != len(sources)
            or len({r["id"] for r in observations}) != len(sources)):
        raise ValueError("Incomplete or duplicate teacher observations")
    qualification = read(study / "qualification.json")
    qualified = {q["id"]: q for q in qualification["rows"]}
    if (set(qualified) != set(sources) or len(qualified) != len(qualification["rows"]) or
            qualification["inherited_sha256"] != digest(OLD_SCOPE / "scope.bin")):
        raise ValueError("Incomplete qualification or changed prior policy")
    for r in observations:
        q = qualified[r["case_id"]]
        if r["id"] != q["teacher_id"] or r["positions"] != q["positions"]:
            raise ValueError("Recorded teaching request differs from receipt")
        if q["status"] == "qualified":
            reply = json.loads(r["answer"].strip().removeprefix("```json").removesuffix("```").strip())
            ref = sources[r["case_id"]]
            receipt = q["receipt"]
            if (r["finish_reason"] != "eos" or not all(reply[k] == ref[k] for k in ("target","scope","exception","applies"))
                    or Fraction(str(reply["price"])) != Fraction(str(ref["price"]))
                    or sha256(r["answer"].encode()).hexdigest() != receipt["answer_sha256"]
                    or sha256(r["prompt"].encode()).hexdigest() != receipt["prompt_sha256"]):
                raise ValueError("Admitted receipt disagrees with observed teacher or independently labelled scene")
        t = r["engine_timings"]
        if (r["route"] != "inkling" or t["cache_n"] != 0 or r["identity"] != identity
                or r["prompt"] != sources[r["case_id"]]["prompt"]
                or r["positions"] != r["prompt_rows"] + r["decode_rows"]
                or r["positions"] != t["prompt_n"] + t["predicted_n"] - 1):
            raise ValueError("Teacher call or position count inconsistent")
    cost = sum(r["positions"] for r in observations)
    if qualification["training_positions"] != cost:
        raise ValueError("Qualification position count disagrees with teacher calls")
    return cost


def candidate(study):
    # Delay importing the candidate so the historical arms can run before training.
    from moc_retail_context import RetailContextModel
    from moc_context_links import contract_id, inventory
    from moc_retail_subcall import TARGET

    seal = study / "candidate-seal.json"
    frozen = read(seal)["sha256"]
    if any(digest(ROOT / name) != expected for name, expected in frozen.items()):
        raise ValueError("Candidate assets changed after freeze")
    checkpoint = study / "retail.bin"
    parent = parent_for(checkpoint)
    model = RetailContextModel.load(checkpoint)
    old_path = study / "historical-arms.json"
    evidence = read(old_path)
    if evidence["old_scope_seal_sha256"] != digest(OLD_SCOPE / "seal.json"):
        raise ValueError("Historic scope baseline changed")
    graphs = OLD["PREVIOUS"] / "arms/pooled/graphs"
    files = read(OLD_SCOPE / "seal.json")["snapshot"]["graph_files"]
    dest = study / "graph-store"
    dest.mkdir(exist_ok=True)
    for name, expected in files.items():
        if digest(graphs / name) != expected:
            raise ValueError("Archived graph differs from sealed reference")
        if not (dest / name).exists():
            copyfile(graphs / name, dest / name)
    if files != {p.name: digest(p) for p in dest.glob("*.apm")}:
        raise ValueError("Study graph store differs from archived source")
    store = RamAdmissions(dest)
    if not prepare(store, parent):
        raise ValueError("Discount graph unavailable")
    links, errors = inventory(dest)
    if errors or len(links) != 1 or links[0].target != contract_id(TARGET):
        raise ValueError("Isolated retail store requires a single intact, typed link")

    spend = teacher_cost(study)
    evidence.update(schema="anpm.context-retail-evaluation.v1",
                    candidate_seal_sha256=digest(seal), checkpoint_sha256=digest(checkpoint), numerical_checkpoints=files,
                    historical_sha256=digest(old_path), training_positions=spend,
                    panel_sha256=digest(ROOT / "benchmarks/context-roots/retail-holdout-v1.json"),
                    grader_sha256=digest(ROOT / "scripts/moc_context_retail_grade.py"),
                    evaluation_script_sha256=digest(Path(__file__)),
                    runtime_sha256=digest(ROOT / "scripts/moc_retail_subcall.py"),
                    learner_sha256=digest(ROOT / "scripts/moc_retail_context.py"),
                    qualification_sha256=digest(study / "qualification.json"),
                    links=[link.__dict__ for link in links])
    for name, cases in panels().items():
        rows = []
        for case in cases:
            row = reviewed_trial(case["prompt"], model, store, parent)
            result = grade(case, served=row["served"], binding=row["bindings"], answer=row["answer"])
            rows.append(dict(id=case["id"], family=case["family"], prompt=case["prompt"], grade=result, **row))
            if row["served"]:
                links_used = row["calls"]
                if (len(links_used) != 1 or links_used[0] != links[0].__dict__ or
                    [n["node_id"] for n in row["node_trace"]] !=
                    [f"{links[0].target}/{i}" for i in range(len(row["node_trace"]))]):
                    raise ValueError("Node trace differs from durable contract IDs")
            elif row["node_trace"] or row["calls"]:
                raise ValueError("A declined request executed a numerical node")
        evidence["panels"][name]["arms"]["context"] = dict(rows=rows, summary=aggregate(name, cases, rows, spend))
    write_durable(study / "evaluation.json", evidence)


def audit(study):
    from moc_context_links import inventory
    evaluation = read(study / "evaluation.json")
    checkpoints = study / "graph-store"
    ids = sorted(p.stem for p in checkpoints.glob("*.apm"))
    links, errors = inventory(checkpoints)
    if (errors or len(links) != 1 or links[0].target not in ids
            or evaluation["links"] != [links[0].__dict__]):
        raise ValueError("The stored link no longer matches the recorded edge")
    identity_checks = {
        "candidate_seal_sha256": study / "candidate-seal.json",
        "checkpoint_sha256": study / "retail.bin",
        "historical_sha256": study / "historical-arms.json",
        "panel_sha256": ROOT / "benchmarks/context-roots/retail-holdout-v1.json",
        "grader_sha256": ROOT / "scripts/moc_context_retail_grade.py",
        "evaluation_script_sha256": Path(__file__),
        "runtime_sha256": ROOT / "scripts/moc_retail_subcall.py",
        "learner_sha256": ROOT / "scripts/moc_retail_context.py",
        "qualification_sha256": study / "qualification.json",
    }
    for key, path in identity_checks.items():
        if digest(path) != evaluation[key]:
            raise ValueError(f"File changed after evaluation: {path}")
    if evaluation["numerical_checkpoints"] != {p.name:digest(p) for p in checkpoints.glob("*.apm")}:
        raise ValueError("Numerical graph bytes changed")
    if evaluation["training_positions"] != teacher_cost(study):
        raise ValueError("Native model ledger changed")
    baseline = read(study / "historical-arms.json")
    row_count = node_count = child_calls = 0
    for name, cases in panels().items():
        for arm, data in evaluation["panels"][name]["arms"].items():
            if arm != "context" and data != baseline["panels"][name]["arms"][arm]:
                raise ValueError("Historical evidence changed")
            rows = data["rows"]
            spend = evaluation["training_positions"] if arm == "context" else 0
            if aggregate(name, cases, rows, spend) != data["summary"]:
                raise ValueError("Independent summary disagrees")
            row_count += len(rows)
            for r in rows:
                node_count += len(r["node_trace"])
                if arm == "context":
                    if (r["calls"] != ([links[0].__dict__] if r["served"] else [])
                            or any(n["node_id"] != f"{links[0].target}/{n['node']}" for n in r["node_trace"])):
                        raise ValueError("Wrong child or execution identity")
                    child_calls += bool(r["calls"])
    report = dict(evaluation_sha256=digest(study / "evaluation.json"), checked_route_decisions=row_count,
                  checked_numerical_nodes=node_count, checked_context_calls=child_calls,
                  exact_graph_bytes=evaluation["numerical_checkpoints"], teacher_positions=teacher_cost(study),
                  checked_teacher_calls=len(list((study / "observations").glob("*.json"))))
    write_durable(study / "independent-audit.json", report)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("baseline", "overlap", "candidate", "audit"))
    parser.add_argument("--study", type=Path, default=STUDY)
    args = parser.parse_args()
    if args.action == "baseline":
        if (args.study / "historical-arms.json").exists():
            parser.error("Choose a new study directory to preserve the first timing observations")
        old_arms(args.study)
    elif args.action == "audit":
        audit(args.study)
    elif args.action == "overlap":
        split_audit(args.study)
    else:
        if (args.study / "evaluation.json").exists():
            parser.error("Choose a new study directory to preserve the first timing observations")
        candidate(args.study)
