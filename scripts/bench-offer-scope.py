"""Qualify paired Inkling lessons, then compare frozen retail scope policies on new prompts."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from time import perf_counter_ns

from moc_client import GENERAL_BUDGET, native_control
from moc_curriculum import write_durable
from moc_offer_scope import ScopeModel, qualify
from moc_offer_scope_grade import grade, load_panel, summarize
from moc_public_binding import Router
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_teacher_graph import execute
from moc_training_supervisor import training_cli

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "benchmarks/offer-scope"
STUDY = ROOT / "docs/experiments/2026-12-07-offer-scope"
PREVIOUS = ROOT / "docs/experiments/2026-12-07-automatic-public-binding"
HISTORICAL = run_path(str(ROOT / "scripts/evaluate-public-binding.py"))


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def previous_assets():
    old = read(PREVIOUS / "seal.json")["arms"]["pooled"]
    folder = PREVIOUS / "arms/pooled"
    router, graphs = folder/"router.bin", folder/"graphs"
    if digest(router) != old["router_sha256"] or {f.name:digest(f) for f in graphs.glob("*.apm")} != old["graph_files"]:
        raise ValueError("Historical serving assets changed")
    return Router.load(router), RamAdmissions(graphs), old


def train(study):
    old_model, store, old = previous_assets()
    identity = read(study/"identity.json")
    if digest(DATA/"train-v1.json")!=identity["train_sha256"] or digest(DATA/"holdout-v1.json")!=identity["holdout_sha256"]:
        raise ValueError("Source or evaluation panel differs from the acquisition")
    examples = read(DATA/"train-v1.json")["examples"]
    rows, groups, observation_hashes = [], defaultdict(list), {}
    positions=0
    ids=set()
    for case in examples:
        f=study/"observations"/(case["id"]+".json")
        raw=read(f)
        if (raw["id"] in ids or raw["case_id"]!=case["id"] or raw["prompt"]!=case["prompt"] or raw["identity"]!=identity or
            raw["route"]!="inkling" or raw["engine_timings"]["cache_n"]!=0):
            raise ValueError("Unmatched or duplicated teaching observation")
        ids.add(raw["id"])
        positions+=raw["positions"]
        observation_hashes[case["id"]]=digest(f)
        ref=case["reference"]
        result=dict(id=case["id"],family=case["family"],request_id=raw["id"],positions=raw["positions"])
        try:
            receipt=qualify(case["prompt"],raw,ref["applies"],ref["price"])
            if any(receipt[key] != ref[key] for key in ("priced_item","offer_item")):
                raise ValueError("Teacher entity attribution differs from the independently generated scene")
        except (ValueError,ArithmeticError) as exc:
            result.update(status="rejected",reason=str(exc))
        else:
            result.update(status="qualified",receipt=receipt)
            groups[case["family"]].append(receipt)
        rows.append(result)
    model=ScopeModel()
    families=[]
    for name,group in sorted(groups.items()):
        try:
            participating = model.learn_family(group)
        except ValueError as exc:
            families.append(dict(family=name,admitted=False,reason=str(exc)))
        else:
            families.append(dict(family=name,admitted=bool(participating),qualified=len(group),paired_evidence=participating))
    write_durable(study/"qualification.json", dict(rows=rows, family_admissions=families, positions=positions))
    model_path=study/"scope.bin"
    model.dump(model_path)
    ScopeModel.load(model_path)
    seal=dict(learner_sha256=digest(ROOT/"scripts/moc_offer_scope.py"),model_sha256=digest(model_path),
              model_bytes=model_path.stat().st_size, snapshot=old, graph_memory=store.measure(),
              observations=observation_hashes, qualification_sha256=digest(study/"qualification.json"),identity=identity,
              grader_sha256=digest(ROOT/"scripts/moc_offer_scope_grade.py"),
              protocol_sha256=digest(DATA/"protocol-v1.md"))
    write_durable(study/"seal.json",seal)


def scoped(prompt,model,store):
    start=perf_counter_ns()
    route=model.predict(prompt)
    result=dict(served=False,answer=None,bindings=route.get("bindings"),reason=route["reason"],
                relations=route.get("relations",[]),signature=route.get("signature"),applies=route.get("applies"),node_trace=[])
    if route["serve"]:
        record=store.lookup(HISTORICAL["context"](route["bindings"]))
        if record:
            def trace(name,fields):
                result["node_trace"].append(dict(name=name,**fields))
            result["answer"]=execute(record["graph"],route["bindings"],trace)[0]
            result["served"]=True
        else:
            result["reason"]="No admitted numerical graph for the bound operation."
    result["elapsed_ms"]=(perf_counter_ns()-start)/1e6
    return result


def apply(case,arm,model,store):
    if arm=="previous":
        trace=HISTORICAL["trial"](case["prompt"],model,store)
        result=dict(served=trace["served"],answer=trace["answer"],bindings=trace["binding"],reason=trace["reason"],
                    elapsed_ms=trace["elapsed_ms"],node_trace=trace["trace"],relations=[])
    else:
        result=scoped(case["prompt"],model,store)
    score=grade(case,served=result["served"],binding=result["bindings"],answer=result["answer"])
    return dict(id=case["id"],family=case["family"],prompt=case["prompt"],grade=score,**result)


def models(study):
    old,store,prior=previous_assets()
    seal=read(study/"seal.json")
    if (seal["snapshot"]!=prior or seal["model_sha256"]!=digest(study/"scope.bin") or
        seal["learner_sha256"]!=digest(ROOT/"scripts/moc_offer_scope.py") or
        seal["qualification_sha256"]!=digest(study/"qualification.json") or
        seal["grader_sha256"]!=digest(ROOT/"scripts/moc_offer_scope_grade.py")):
        raise ValueError("Model, code or starting graph changed after training")
    return {"previous":old,"empty":ScopeModel(),"learned":ScopeModel.load(study/"scope.bin")},store


def evaluate(study):
    target=study/"evaluation.json"
    if target.exists():
        raise ValueError("Use a fresh directory to preserve the published timing observations.")
    arms,store=models(study)
    panel=load_panel()
    spend=read(study/"qualification.json")["positions"]
    result=dict(seal_sha256=digest(study/"seal.json"),arms={},regression={})
    for arm,model in arms.items():
        rows=[apply(case,arm,model,store) for case in panel]
        stats=summarize([r["grade"] for r in rows],spend if arm=="learned" else 0)
        result["arms"][arm]=dict(summary=stats,rows=rows)
    old_data=ROOT/"benchmarks/public-binding"
    prior_cases = read(old_data/"holdout-v1.json")["cases"]+read(old_data/"deployment-guards-v1.json")["cases"]
    for arm in ("previous","learned"):
        result["regression"][arm]=[apply(c,arm,arms[arm],store) for c in prior_cases]
    write_durable(target,result)


def control(prompt):
    start=perf_counter_ns()
    raw=native_control(prompt,None,general_text=True,max_tokens=GENERAL_BUDGET)
    elapsed=(perf_counter_ns()-start)/1e6
    if raw["route"]!="inkling" or raw["engine_timings"]["cache_n"]:
        raise ValueError("Control must be ordinary cache-disabled Inkling")
    return dict(id=raw["id"],route="Inkling only",answer=raw["answer"],finish_reason=raw["finish_reason"],
                elapsed_ms=elapsed,positions=raw["prompt_rows"]+raw["decode_rows"],engine_timings=raw["engine_timings"])


def controls(study):
    result=read(study/"evaluation.json")
    arms,store=models(study)
    previous={r["id"]:r for r in result["arms"]["previous"]["rows"]}
    rows=result["arms"]["learned"]["rows"]
    selections=(lambda r:r["grade"]["outcome"]=="correct_serve",
                lambda r:previous[r["id"]]["grade"]["outcome"]=="wrong_accept" and r["grade"]["outcome"]=="correct_deferral",
                lambda r:r["grade"]["outcome"]=="correct_deferral")
    chosen=[]
    for matches in selections:
        first=next((r for r in rows if r not in chosen and matches(r)),None)
        if first:
            chosen.append(first)
    path=study/"controls.json"
    report=read(path) if path.exists() else dict(evaluation_sha256=digest(study/"evaluation.json"),rows=[])
    if report["evaluation_sha256"]!=digest(study/"evaluation.json"):
        raise ValueError("Controls are associated with a different evaluation")
    for case in chosen:
        if any(r["id"]==case["id"] for r in report["rows"]):
            continue
        require_headroom()
        folder=study/"control-calls"
        raw_path=folder/(case["id"]+"-direct.json")
        if not raw_path.exists():
            write_durable(raw_path,control(case["prompt"]))
        direct=read(raw_path)
        start=perf_counter_ns()
        decision=scoped(case["prompt"],arms["learned"],store)
        if decision["served"]:
            hybrid=dict(route="ANPM only",answer=decision["answer"],positions=0)
        else:
            raw=control(case["prompt"])
            hybrid={**raw,"route":"ANPM → Inkling fallback"}
        hybrid["elapsed_ms"]=(perf_counter_ns()-start)/1e6
        hybrid["scope_ms"]=decision["elapsed_ms"]
        hybrid["reason"]=decision["reason"]
        report["rows"].append(dict(id=case["id"],prompt=case["prompt"],control=direct,hybrid=hybrid))
        write_durable(path,report)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("train","evaluate","controls"))
    parser.add_argument("--study",type=Path,default=STUDY)
    args=parser.parse_args()
    if args.action=="train" and (args.study/"seal.json").exists():
        raise ValueError("Training is sealed. Use a fresh study for a repeat.")
    {"train":train,"evaluate":evaluate,"controls":controls}[args.action](args.study)
    return 0


if __name__=="__main__":
    raise SystemExit(training_cli(main,__file__))
