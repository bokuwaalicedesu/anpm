"""Freeze independently trained source arms, score transfer, and measure matched controls."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from moc_admission import ram_admission_store
from moc_client import GENERAL_BUDGET, native_control
from moc_curriculum import write_durable
from moc_percentage import bind, contract, oracle
from moc_public_binding import Router
from moc_public_binding_grade import grade, load_panel, parse_display, summarize
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_teacher_graph import POLICY, SCHEMA, execute
from moc_training_supervisor import training_cli


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-automatic-public-binding"
DATA = ROOT / "benchmarks/public-binding"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def context(b):
    return {**contract(b), "policy": POLICY, "graph_schema": SCHEMA}


def store_graph(store, key, graph, evidence, bindings=None):
    prior = store.lookup(key)
    if prior is not None:
        if bindings and execute(prior["graph"], bindings)[1] != oracle(bindings):
            raise ValueError("Resident pathway disagrees with independently checked lesson")
        return False
    store.admit(key, [node["op"] for node in graph["nodes"]], evidence, graph=graph)
    store.flush(key)
    return True


def materialize(study):
    qualification = read(study / "qualification.json")
    if not qualification["complete"]:
        raise ValueError("Qualification is incomplete")
    seal_path = study / "seal.json"
    sources = {name: digest(ROOT / "scripts" / name) for name in
               ("moc_public_binding.py","moc_public_binding_grade.py","moc_teacher_graph.py","moc_percentage.py","evaluate-public-binding.py")}
    signature = dict(training_sha256=digest(study / "qualification.json"), inputs=qualification["identity"], code=sources)
    if seal_path.exists():
        old = read(seal_path)
        if old["signature"] != signature:
            raise ValueError("Frozen study changed. Use a new study directory for another evaluation.")
        return old
    personal = ram_admission_store()
    path = study / "initial-memory.json"
    if not path.exists():
        records = [r for r in personal.records() if r["contract"].get("domain") == "percentage_change" and r.get("graph")]
        write_durable(path, dict(rows=records, memory=personal.measure()))
    initial = read(path)
    result = dict(signature=signature, initial_memory_sha256=digest(path), arms={})
    for name in ("baseline","gsm8k","aqua","pooled"):
        directory = study / "arms" / name
        store = RamAdmissions(directory / "graphs")
        for r in initial["rows"]:
            store_graph(store,r["contract"],r["graph"],r["provenance"])
        model = Router()
        lessons, new_ops = [], []
        for r in qualification["results"]:
            if name != "pooled" and name != r["source"] or r["status"] != "qualified":
                continue
            q = r["qualified"]
            model.learn(q)
            lessons.append(r["id"])
            if store_graph(store,context(q["bindings"]),q["graph"],q["evidence"],q["bindings"]):
                new_ops.append(q["bindings"]["operation"])
        directory.mkdir(parents=True, exist_ok=True)
        artifact = directory / "router.bin"
        model.dump(artifact)
        # A restarted reader uses only the portable artifact and persisted graphs.
        Router.load(artifact)
        graph_files = {p.name: digest(p) for p in sorted(store.path.glob("*.apm"))}
        result["arms"][name] = dict(router_sha256=digest(artifact), router_bytes=artifact.stat().st_size,
                                    graph_files=graph_files, lessons=lessons, new_graph_operations=new_ops,
                                    graph_memory=store.measure())
    write_durable(seal_path,result)
    return result


def trial(prompt, model, store):
    start = perf_counter_ns()
    binding = bind(prompt)
    origin = "existing percentage binder" if binding else "learned source phrases"
    if binding is None:
        binding = model.bind(prompt)
    record = store.lookup(context(binding)) if binding else None
    stages, answer = [], None
    if record:
        def visit(name, fields):
            stages.append(dict(name=name, **fields))
        answer = execute(record["graph"],binding,visit)[0]
        reason = "Inputs and requested result bound to a qualified numerical graph."
    else:
        reason = "Language binder declined." if not binding else "No admitted graph for this operation."
    return dict(served=record is not None, binding=binding, binder=origin if binding else None,
                answer=answer, trace=stages, reason=reason, elapsed_ms=(perf_counter_ns()-start)/1e6)


def evaluate(study):
    seal = materialize(study)
    qualification = read(study / "qualification.json")
    panel = load_panel()
    stress_path = DATA / "deployment-guards-v1.json"
    stress_sha = digest(stress_path)
    if stress_sha != "f8c1e3a0c8afb9339ba4edb8d3292fba29ce3fb022a67b788daf65b641b30e94":
        raise ValueError("Deployment panel seal changed")
    stress = read(stress_path)["cases"]
    evaluation = dict(seal=seal, arms={})
    base_correct = set()
    for name, artifact in seal["arms"].items():
        directory = study / "arms" / name
        binary = directory / "router.bin"
        if digest(binary)!=artifact["router_sha256"] or artifact["graph_files"] != {p.name:digest(p) for p in (directory/"graphs").glob("*.apm")}:
            raise ValueError("Sealed arm changed")
        model = Router.load(binary)
        store = RamAdmissions(directory / "graphs")
        rows = []
        for case in panel:
            obs = trial(case["prompt"], model, store)
            judgement = grade(case, served=obs["served"], binding=obs["binding"], answer=obs["answer"])
            rows.append(dict(id=case["id"],prompt=case["prompt"], grade=judgement, **obs))
        spend = qualification["positions"]
        cost = sum(spend.values()) if name == "pooled" else spend.get(name,0)
        stats = summarize([r["grade"] for r in rows],cost)
        correct = {r["id"] for r in rows if r["grade"]["outcome"] == "correct_serve"}
        if name == "baseline":
            base_correct = correct
        gained, lost = len(correct-base_correct), len(base_correct-correct)
        stats.update(new_correct=gained, regressed=lost, incremental_correct=gained-lost,
                     incremental_per_1000=(gained-lost)*1000/cost if cost else None)
        evaluation["arms"][name]=dict(summary=stats,rows=rows)
        if name == "pooled":
            stress_rows = []
            for case in stress:
                result = trial(case["prompt"], model, store)
                judgement = grade(case, served=result["served"], binding=result["binding"], answer=result["answer"])
                stress_rows.append(dict(id=case["id"],prompt=case["prompt"],grade=judgement,**result))
            evaluation["deployment_check"] = dict(panel_sha256=stress_sha, rows=stress_rows,
                summary=summarize([r["grade"] for r in stress_rows],0))
    target = study/"evaluation.json"
    if target.exists():
        raise ValueError("Preserve published timing observations. Use a new directory for a repeat.")
    write_durable(target,evaluation)


def controls(study):
    panel = {x["id"]: x for x in load_panel()}
    report = read(study / "evaluation.json")
    candidates = report["arms"]["pooled"]["rows"]
    # One fixed selection policy for paired serving controls; no featurization or training follows.
    chosen = [r for r in candidates if r["served"]][:2] + [r for r in candidates
              if not r["served"] and r["grade"]["supported"]][:1] + [r for r in candidates if not r["grade"]["supported"]][:1]
    if len({r["id"] for r in chosen}) != len(chosen):
        chosen = list({r["id"]:r for r in chosen}.values())
    path = study / "controls.json"
    result = read(path) if path.exists() else {"evaluation_sha256":digest(study/"evaluation.json"),"rows":[]}
    if result["evaluation_sha256"] != digest(study/"evaluation.json"):
        raise ValueError("Controls belong to another evaluation")
    done = {r["case_id"] for r in result["rows"]}
    for row in chosen:
        if row["id"] in done:
            continue
        require_headroom()
        t=perf_counter_ns()
        run=native_control(row["prompt"],None,general_text=True,max_tokens=GENERAL_BUDGET)
        wall_ms=(perf_counter_ns()-t)/1e6
        if run["engine_timings"]["cache_n"] or run["route"]!="inkling":
            raise RuntimeError("Expected an independent ordinary native call")
        expected=panel[row["id"]]["expected"]
        match=(parse_display(run["answer"])==(Fraction(expected["amount"]),expected["unit"])) if expected else None
        result["rows"].append(dict(case_id=row["id"],prompt=row["prompt"],answer=run["answer"],id=run["id"],
                                   elapsed_ms=wall_ms,positions=run["prompt_rows"]+run["decode_rows"],
                                   prompt_rows=run["prompt_rows"],decode_rows=run["decode_rows"],route=run["route"],
                                   finish_reason=run["finish_reason"],numeric_answer_passed=match,
                                   rendered_prompt=run["rendered_prompt"],engine_timings=run["engine_timings"]))
        write_durable(path,result)


if __name__ == "__main__":
    def main():
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("action", choices=("freeze","evaluate","controls"))
        parser.add_argument("--study", type=Path, default=STUDY)
        args=parser.parse_args()
        dict(freeze=materialize,evaluate=evaluate,controls=controls)[args.action](args.study)
        return 0
    raise SystemExit(training_cli(main,__file__))
