"""Paired WSL study of a frozen grammar, an example-trained order router and direct Inkling."""
import argparse
import fcntl
from decimal import Decimal
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import runpy
from time import perf_counter_ns
from types import SimpleNamespace

from inkling import save_report
from moc_admission import ram_admission_store
from moc_curriculum_assets import save_assets
from moc_curriculum_teacher import AMOUNT_POLICY, teacher
from moc_money_composition import serve as grammar_serve

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PANEL = ROOT / "benchmarks/curriculum-eval/ordering-phrases-v1.json"
DIGEST = "250667717e886e6a21137e5dc522f151e81b362236b6a6ab86b1cc13e7a35e8c"
PANELS = {"phrases-v1": (PANEL,DIGEST),
          "scope-v2": (ROOT/"benchmarks/curriculum-eval/ordering-scope-transfer-v2.json",
                       "055c9a2088994b980f1fb4d39155bd2ad835bcd57c4410f7148f1a7531d77d68")}
FROZEN = ROOT / "docs/experiments/2026-12-07-learned-order"
SHARED = runpy.run_path(str(HERE / "bench-continual-composition.py"))
NAME = {"grammar":"Earlier grammar", "learned":"Learned ordering", "direct":"Inkling only"}


def ms(start):
    return (perf_counter_ns() - start) / 1e6


def teacher_call(prompt, endpoint):
    return teacher({"prompt": prompt}, endpoint, policy=AMOUNT_POLICY)


def answer_amount(text):
    match = re.fullmatch(r"\s*(?:USD\s*|\$)(\d+(?:\.\d+)?)\s*[.!]?\s*",text,re.I)
    return Decimal(match[1]) if match else None


def grade_answer(case, answer):
    """Check an ordinary answer independently of whether the router emitted the right decision."""
    raw = case.get("expected")
    if raw is not None:
        return "Correct amount" if answer_amount(answer) == Decimal(raw) else "Incorrect / incomplete"
    if "expected" not in case:
        return "Unscored"
    if case["id"] == "additional-work":
        return "Correct group total" if answer_amount(answer) == Decimal("218.40") else "Group total incomplete / wrong"
    if case["id"] == "negated-scope":
        return "Correct fee-only amount" if answer_amount(answer) == 90 else "Did not honor exclusion"
    if case["id"] == "no-order-tie" and answer_amount(answer) == 33:
        return "Correct amount, order indeterminate"
    # Avoid inferring a clarification merely because a reply is nonnumeric. Retain the full text.
    question = bool(re.search(r"\?|\b(?:please (?:specify|clarify|confirm|provide)|need to know|could you)\b", answer,re.I))
    mentioned = re.search(r"(?:rate|percent|discount)" if case["id"] == "missing-rate" else
                          r"(?:order|first|before|after|precede|sequence)",answer,re.I)
    return "Asked for relevant clarification" if question and mentioned else "Unresolved / assumed"


def grade_path(case, execution):
    if "expected" not in case:
        return "Unscored"
    if not (execution and execution.get("accepted")):
        return "Correct deferral" if case["expected"] is None else "Missed supported order"
    if case["expected"] is None:
        return "Incorrect acceptance"
    actual = [p["operation"] for p in execution["pathways"]]
    if actual != case["order"]:
        return "Wrong order"
    return "Correct graph and amount" if answer_amount(execution["answer"]) == Decimal(case["expected"]) else "Wrong amount"


def evaluate_case(case, index, store, endpoint, learned_fn, model_call=teacher_call, check=lambda: None,
                  completed=None, on_completed=lambda arms: None):
    arms = dict(completed or {})
    sequence = ["direct","grammar","learned"]
    if store is None:
        sequence = ["direct"]
    else:
        offset = index % len(sequence)
        sequence = sequence[offset:] + sequence[:offset]
    for arm in sequence:
        if arm in arms:
            continue
        check()
        if arm == "direct":
            arms[arm] = model_call(case["prompt"], endpoint)
            on_completed(arms)
            continue
        start = perf_counter_ns()
        served = (grammar_serve if arm == "grammar" else learned_fn)(store, case["prompt"])
        gate_ms = ms(start)
        accepted = bool(served and served.get("accepted"))
        fallback = None if accepted else model_call(case["prompt"],endpoint)
        full_ms = ms(start)
        arms[arm] = {"route":"ANPM only" if accepted else "ANPM → Inkling fallback",
                     "reason":(served or {}).get("reason") or "The binder did not recognize this whole request.",
                     "graph_ms":gate_ms,"elapsed_ms":full_ms,"graph":served,"fallback":fallback,
                     "positions":0 if accepted else fallback["positions"],
                     "answer":served["answer"] if accepted else fallback["answer"],
                     "grade":grade_path(case,served)}
        on_completed(arms)
    for arm,data in arms.items():
        data["answer_grade"] = grade_answer(case,data["answer"])
    return {"id":case["id"],"prompt":case["prompt"],"arms":arms,"arm_order":sequence,
            "case":case}


def trace_and_assets(folder, row, first):
    direct = row["arms"]["direct"]
    root = Path("assets") if first else Path("assets/cases")/row["id"]
    assets = {"baseline":save_assets(folder, root/"inkling", "Inkling only", direct["answer"]), "candidate":[]}
    old = row["arms"].get("grammar",{})
    new = row["arms"].get("learned",{})
    if new:
        assets["candidate"] = save_assets(folder,root/"anpm",new["route"],new["answer"])
        previous_dir = folder/"assets"/"previous"/row["id"]
        previous_dir.mkdir(parents=True,exist_ok=True)
        (previous_dir/"answer.txt").write_text(old["answer"]+"\n")
    trace = SHARED["make_trace"](row, direct, new.get("graph"),new.get("elapsed_ms"),new.get("fallback"),assets)
    trace["output_policy"] = AMOUNT_POLICY
    trace["order_comparison"] = {
        "previous_route":old.get("route"),"previous_ms":old.get("elapsed_ms"),
        "previous_graph_ms":old.get("graph_ms"),"previous_reason":old.get("reason"),
        "previous_grade":old.get("grade"),"previous_answer":old.get("answer"),
        "learned_graph_ms":new.get("graph_ms"),"grade":new.get("grade"),
        "decision":(new.get("graph") or {}).get("order_decision"),
        "reason":new.get("reason"),"direct_answer_grade":direct["answer_grade"],
        "final_answer_grade":new.get("answer_grade"),"expected_order":row["case"].get("order"),
    }
    row["trace"] = trace
    save_report(folder/("composition-trace.json" if first else "trace-"+row["id"]+".json"),trace)


def snapshot(store):
    if store is None:
        return {}
    files = list(store.path.glob("*.apm")) + list((store.path/"routers").glob("money-order-v1.*"))
    digests = {}
    for path in sorted(files):
        if path.is_file():
            with path.open("rb") as stream:
                digests[str(path.relative_to(store.path))] = file_digest(stream,"sha256").hexdigest()
    return digests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--store",type=Path)
    parser.add_argument("--panel",choices=PANELS,default="phrases-v1")
    frozen = parser.add_mutually_exclusive_group()
    frozen.add_argument("--frozen-v1",action="store_true",help="Use the archived initial order router and executor.")
    frozen.add_argument("--frozen-v2",action="store_true",help="Use the archived scoped order router and executor.")
    parser.add_argument("--endpoint")
    parser.add_argument("--prompt")
    parser.add_argument("--inkling-only",action="store_true")
    parser.add_argument("--resume",action="store_true",help="Reuse verified completed arm measurements after interruption.")
    args = parser.parse_args()
    if args.prompt is not None and not 0<len(args.prompt.strip())<=4096:
        parser.error("Use 1 to 4,096 characters for a custom prompt.")
    folder = args.output.expanduser().resolve()
    folder.mkdir(parents=True,exist_ok=True)
    with (folder / ".evaluation.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("This evaluation directory already has an active writer.")
        run_evaluation(args,folder,parser)


def run_evaluation(args,folder,parser):
    from moc_ram_guard import guarded_training, require_headroom, LowMemoryError
    old_run = folder / "run.json"
    if args.resume != old_run.exists():
        parser.error("Use --resume for an existing run, or choose a fresh output directory.")
    if not args.resume and any((folder / x).exists() for x in ("desktop-study.json","composition-trace.json","arm-records")):
        parser.error("Existing evaluation outputs need a matching run record.")
    require_headroom()
    original = json.loads(old_run.read_bytes()) if args.resume else None
    if original and original.get("schema") != "anpm.order-eval.v1":
        parser.error("This directory contains a different experiment.")
    panel,reference_digest = PANELS[args.panel]
    if sha256(panel.read_bytes()).hexdigest() != reference_digest:
        raise ValueError("Frozen evaluation panel changed")
    cases = [{"id":"custom","prompt":args.prompt,"group":"Interactive"}] if args.prompt else json.loads(panel.read_bytes())["cases"]
    digest = sha256(args.prompt.encode()).hexdigest() if args.prompt is not None else reference_digest
    frozen = args.frozen_v1 or args.frozen_v2
    predictor_file = "predictor-scoped-frozen.py" if args.frozen_v2 else "predictor-frozen.py"
    options = SimpleNamespace(endpoint=args.endpoint,mode="compare",curriculum=SHARED["CURRICULUM"])
    store = learned_fn = None
    if not args.inkling_only:
        from moc_learned_order import serve
        if frozen:
            predictor = runpy.run_path(str(FROZEN/predictor_file))
            executor = runpy.run_path(str(FROZEN/"executor-frozen.py"))
            frozen_model = json.loads((FROZEN/"router.json").read_bytes())
            def learned_fn(store,prompt):
                start = perf_counter_ns()
                binding = predictor["bind_order"](prompt,frozen_model)
                if binding is None:
                    return None
                result = executor["serve_binding"](store,binding,start)
                result["order_decision"] = binding["order_decision"]
                return result
        else:
            learned_fn = serve
        store = ram_admission_store(args.store)
    before = snapshot(store)
    run={"schema":"anpm.order-eval.v1","mode":"inkling-only" if args.inkling_only else "compare" if args.prompt else "study",
         "panel":"custom" if args.prompt is not None else args.panel, "reference_panel":args.panel,
         "predictor_release":"archived v2" if args.frozen_v2 else "archived v1" if args.frozen_v1 else "installed",
         "status":"running","started":SHARED["utc"](),"checkpoint_sha256":before,"cases":[],
         "initial_memory":None if store is None else store.measure()}
    if original:
        run = original
    allow_save = False
    try:
        with guarded_training() as guard:
            env = SHARED["environment"](options)
            source_paths = [Path(__file__), HERE/"moc_learned_order.py", HERE/"moc_money_composition.py",
                            HERE/"moc_money_learning.py", HERE/"moc_curriculum_teacher.py", HERE/"moc_ram_guard.py",
                            HERE/"path_native_client.py", HERE/"bench-continual-composition.py"]
            if frozen:
                source_paths.extend(FROZEN/n for n in (predictor_file,"executor-frozen.py","router.json"))
            env.update(evaluation_sha256=digest,panel=run["panel"],reference_panel_sha256=reference_digest,predictor_release=run["predictor_release"],
                       source_sha256={p.name:sha256(p.read_bytes()).hexdigest() for p in source_paths if p.exists()})
            env.pop("curriculum_sha256",None)
            identity = {"checkpoints":before,"model":env["model_sha256"],"engine":env["engine"],
                        "policy":AMOUNT_POLICY,"sources":env["source_sha256"],"evaluation":digest,
                        "prompt":args.prompt,"inkling_only":args.inkling_only,"sampler":env["sampler"],
                        "endpoint":env["endpoint"],"context":env["context"]}
            identity_sha = sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
            if original and not original.get("identity_sha256") and not original.get("cases") and not any((folder/"arm-records").glob("*.json")):
                # A first launch failed before any measurements or successful connection.
                original = None
            if original and original.get("identity_sha256") != identity_sha:
                raise ValueError("Cannot resume: inputs, model, code, settings or checkpoints changed.")
            if not original:
                save_report(folder/"environment.json",env)
                run.update(identity_sha256=identity_sha,starting_headroom=guard.check())
            allow_save = True
            run["status"] = "running"
            run.pop("error",None)
            save_report(folder/"run.json",run)
            for index,case in enumerate(cases):
                if index < len(run["cases"]):
                    if run["cases"][index]["case"] != case:
                        raise ValueError("Inconsistent completed prompt on resume.")
                    continue
                print(f"Case {index+1}/{len(cases)}: {case['id']}",flush=True)
                arm_file = folder/"arm-records"/(case["id"]+".json")
                cached = json.loads(arm_file.read_bytes()) if args.resume and arm_file.is_file() else {}
                if cached and (cached["identity_sha256"] != identity_sha or cached["case"] != case):
                    raise ValueError("Invalid partial-arm identity.")
                def save_arm(arms):
                    save_report(arm_file,{"identity_sha256":identity_sha,"case":case,"arms":arms})
                row = evaluate_case(case,index,store,args.endpoint,learned_fn,check=guard.check,
                                    completed=cached.get("arms"),on_completed=save_arm)
                guard.check()
                trace_and_assets(folder,row,index==0)
                run["cases"].append(row)
                save_report(folder/"run.json",run)
            run["ending_headroom"] = guard.check()
        if before != snapshot(store):
            raise RuntimeError("Pathway or order-router checkpoint changed during evaluation.")
        run.update(status="complete",finished=SHARED["utc"](),final_memory=None if store is None else store.measure())
        save_report(folder/"run.json",run)
        from moc_order_eval_report import publish
        publish(folder,run)
    except Exception as exc:
        if allow_save or not args.resume:
            run.update(status="memory_stop" if isinstance(exc,LowMemoryError) else "failed",error=str(exc),finished=SHARED["utc"]())
            save_report(folder/"run.json",run)
        raise


if __name__ == "__main__":
    from moc_training_supervisor import training_cli
    raise SystemExit(training_cli(main,__file__))
