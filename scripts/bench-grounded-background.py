"""Matched teaching and bypass trials with asynchronous GPU-backed graph acquisition."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import runpy
import threading
from time import perf_counter_ns
from urllib.request import build_opener, ProxyHandler

from playwright.sync_api import sync_playwright
from inkling import save_report as write
from moc_curriculum import CurriculumTrainer
from moc_experiment_assets import collect_grounded_assets
from moc_grounded import bind, try_serve, contract
from moc_ram import RamAdmissions

HERE = Path(__file__).resolve().parent
SIX = runpy.run_path(str(HERE / "bench-grounded-pairs.py"))
ms = SIX["milliseconds"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("background",), default="background")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:18773")
    parser.add_argument("--replay-quote", type=Path, required=True)
    opts = parser.parse_args()
    folder = opts.output.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        parser.error("Choose a fresh experiment directory")
    try:
        run(opts, folder)
    except Exception as exc:
        record = folder / "run.json"
        partial = json.loads(record.read_bytes()) if record.is_file() else {"schema": "anpm.grounded-background.v1"}
        partial.update(status="failed", failed_at_utc=datetime.now(timezone.utc).isoformat(),
                       error=f"{type(exc).__name__}: {exc}")
        write(record, partial)
        raise


def run(opts, folder):
    source_names = ("moc_curriculum.py", "bench-grounded-background.py", "bench-grounded-pairs.py",
                    "moc_grounded_compiler.py", "grade-supported-six.py")
    source_hashes = {name: SIX["digest"](HERE / name) for name in source_names}
    dests = {key: folder/key for key in ("direct","teacher","repeat","contention")}
    for dest in dests.values():
        dest.mkdir()
    opener = lambda: build_opener(ProxyHandler({}))
    with opener().open(opts.endpoint+"/props", timeout=10) as f:
        props = json.load(f)
    if not props["modalities"].get("vision") or props["default_generation_settings"]["params"]["n_predict"] != -1:
        raise ValueError("Use the auto-fit multimodal server")
    original = json.loads(SIX["SUPPORTED"]["PAIRED"].read_bytes())
    cases = [{k:c[k] for k in ("id","prompt","name")} for c in original["cases"]]
    SIX["SUPPORTED"]["prepare_images"](folder)
    instant = original["fixture_clock"]
    store = RamAdmissions(folder / "pathways")
    busy = threading.Event()
    report = {"schema":"anpm.grounded-background.v1","status":"running","initial_memory":store.measure(),
              "started_at_utc":datetime.now(timezone.utc).isoformat(),"source_sha256":source_hashes,
              "server":{k:props.get(k) for k in ("model_path","build_info","model_alias")},
              "receipt":json.loads(opts.replay_quote.read_bytes()),"direct":[],"foreground":[],"jobs":[],"repeat":[]}

    write(folder / "run.json", report)

    def progress(phase, index, name):
        print(json.dumps({"event":"case", "pass":phase, "index":index, "total":len(cases), "name":name}), flush=True)

    def response(case, phase, check_store=False):
        row = {k:case[k] for k in ("id","prompt","name")}
        start = perf_counter_ns()
        tools, row["evidence"] = SIX["evidence_for"](case, folder, instant, opts.replay_quote)
        if check_store:
            binding = bind(row["prompt"])
            result,row["gate_reason"] = try_serve(store,binding,**tools)
            if result is not None:
                raise ValueError("Expected a genuine teacher miss")
        SIX["inkling"](opener(), opts.endpoint, props["model_alias"], row, tools)
        SIX["extract_artifact"](row,dests[phase])
        row["elapsed_ms"] = ms(start)
        return row

    def learn(case, answer, store, background_call):
        # A Playwright connection is confined to its own worker thread.
        row = deepcopy(answer)
        row["model_calls"] = 1
        row.setdefault("gate_reason", "No applicable stored graph")
        binding = bind(case["prompt"])
        tools, evidence = SIX["evidence_for"](case, folder, instant, opts.replay_quote)
        if evidence != row["evidence"]:
            raise ValueError("Qualification evidence changed")
        def notified(function,*args):
            def use_device():
                busy.set()
                return function(*args)
            return background_call(use_device)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(chromium_sandbox=True)
            row["grade"] = SIX["GRADE"](browser,row,dests["teacher"])
            SIX["qualify"](row,store,binding,tools,browser,dests["teacher"],opts.endpoint,notified)
            browser.close()
        learned = row["learning"]
        return {"status":"admitted" if learned["admitted"] else "rejected","contract":contract(binding),
                "learning":learned,"grade":row["grade"],"compiler_attempts":row.get("compiler_attempts",[]),
                "compiler_positions":row.get("compiler_positions",0),"compiler_ms":row.get("compiler_ms",0)}

    for case in cases:
        case["curriculum_version"] = "grounded-six-background-v1"
    with CurriculumTrainer(folder/"journal",store,lambda c: response(c,"teacher",True),learn) as trainer:
        # Known foreground burst. The worker already grades while the next request generates.
        with trainer.foreground():
            for i,case in enumerate(cases):
                if i%2 == 0:
                    direct = response(case,"direct")
                receipt = trainer.teach(case)
                if i%2:
                    direct = response(case,"direct")
                if direct["model_request_sha256"] != receipt["answer"]["model_request_sha256"]:
                    raise ValueError("Bypass and training requests differ")
                report["direct"].append(direct)
                report["foreground"].append(receipt)
                write(folder/"run.json",report)
                progress("Delivered teacher answer", i + 1, case["name"])
        # Measure a real new request arriving after a nonpreemptible compiler call has started.
        if not busy.wait(120):
            raise RuntimeError("No background compiler acquired the GPU")
        arrival = trainer.activity
        queued = perf_counter_ns()
        def probe_after_device_grant():
            wait_ms = ms(queued)
            return wait_ms, response(cases[2], "contention")
        wait_ms, probe = trainer.foreground_call(probe_after_device_grant)
        report["contention"] = {"total_ms":ms(queued), "wait_to_device_ms":wait_ms,
                                "owner_at_arrival":arrival["device_owner"], "response":probe}
        write(folder / "run.json", report)
        for i, receipt in enumerate(report["foreground"]):
            job = trainer.wait(receipt["job_id"],timeout=1800)
            report["jobs"].append(job)
            write(folder/"run.json",report)
            progress("Background qualification", i + 1, cases[i]["name"])
        incomplete = [(cases[i]["id"], j["status"], j.get("error") or j.get("result", {}).get("learning", {}).get("reason"))
                      for i, j in enumerate(report["jobs"]) if j["status"] != "admitted"]
        if incomplete:
            raise RuntimeError(f"Background admission incomplete: {incomplete}")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(chromium_sandbox=True)
        for direct in report["direct"]:
            direct["grade"] = SIX["GRADE"](browser,direct,dests["direct"])
        for i, case in enumerate(cases):
            repeat = SIX["process"](case,"second",opts,folder,dests["repeat"],store,browser,opener(),props,instant)
            report["repeat"].append(repeat)
            write(folder / "run.json", report)
            progress("Repeat", i + 1, case["name"])
        browser.close()
    report.update(status="complete", final_memory=store.measure(), finished_at_utc=datetime.now(timezone.utc).isoformat())
    collect_grounded_assets(folder, {"direct":report["direct"], "teacher":[f["answer"] for f in report["foreground"]],
                                    "repeat":report["repeat"]})
    write(folder/"run.json",report)
    publish(folder,report)


def publish(folder,r):
    pairs,cases=[],[]
    if any(len(r[arm]) != 6 for arm in ("direct", "foreground", "jobs", "repeat")):
        raise ValueError("Six completed matched observations per arm are required for publication")
    for d,f,j,h in zip(r["direct"],r["foreground"],r["jobs"],r["repeat"]):
        answer=f["answer"]
        if d["id"] != answer["id"] or d["id"] != h["id"] or f["job_id"] != j["job_id"]:
            raise ValueError("Mismatched task or job in the collected comparison")
        graph_hit = h["route_kind"] in ("anpm_only", "anpm_evidence") and h["positions"] == 0
        pairs.append({"id":d["id"],"name":d["name"],"prompt":d["prompt"],
            "baseline":{"route":"Inkling bypass","elapsed_ms":d["elapsed_ms"],"positions":d["positions"],"grade":"Pass" if d["grade"]["pass"] else "Failed"},
            "candidate":{"route":"Inkling + queued learning","elapsed_ms":f["foreground_ms"],"positions":answer["positions"],
                         "grade":"Pass" if j["result"]["grade"]["pass"] else "Failed",
                         "timing_scope":"Request through durable handoff, before background compilation"}})
        cases.append({"name":d["name"],"expected":"Pass both ordinary answers and serve the correct repeat from ANPM with zero Inkling positions",
            "predicted":h["route"],"group":"Six grounded cases","correct":bool(graph_hit and h["grade"]["pass"] and d["grade"]["pass"] and j["result"]["grade"]["pass"]),
            "details":{"case_id":d["id"],"prompt":d["prompt"],"first_answer":d["answer"],"second_answer":answer["answer"],
                       "durable_handoff_ms":f["enqueue_ms"],"background_compiler_ms":j["result"]["compiler_ms"],
                       "background_compiler_positions":j["result"]["compiler_positions"],"repeat_route":h["route"],"repeat_time_ms":h["elapsed_ms"],
                       "repeat_positions":h["positions"],"repeat_grade":h["grade"],"repeat_answer":h["answer"],
                       "direct_model_ms":d.get("model_call_ms"),"training_model_ms":answer.get("model_call_ms"),
                       "background_job_ms":j.get("training_ms"),"inputs":answer.get("evidence",[])}})
    totals={k:sum(x[key] for x in r[arm]) for k,arm,key in [
        ("direct_ms","direct","elapsed_ms"),("foreground_ms","foreground","foreground_ms"),("handoff_ms","foreground","enqueue_ms"),
        ("repeat_ms","repeat","elapsed_ms")]}
    totals["compiler_ms"]=sum(j["result"]["compiler_ms"] for j in r["jobs"])
    probe = r["contention"]
    totals["contention_wait_ms"] = (probe["wait_to_device_ms"] if "wait_to_device_ms" in probe
                                    else probe["total_ms"] - probe["response"]["elapsed_ms"])
    write(folder/"totals.json",totals)
    desc="How much time does an Inkling request spend waiting when its graph is learned on a background thread?"
    metrics=[{"label":k.replace("_ms","").replace("_"," ").capitalize(),"value":f"{v:,.3f} ms",
              "scope":("One foreground probe, measured to device grant" if "wait_to_device_ms" in probe else
                       "One foreground probe, total latency minus request time") if k=="contention_wait_ms" else "Sum across six requests"} for k,v in totals.items()]
    write(folder/"desktop-study.json",{"schema":"anpm.desktop-study.v1","iteration":"continual","rerun_key":"grounded-background","title":"Background learning on the six grounded tasks",
        "description":desc,"arm_names":["Inkling bypass","Inkling + durable handoff"],"pairs":pairs,"cases":cases,
        "metrics":metrics,"method":[{"label":"Ordering","value":"Interleaved within each pair. Bypass ran first for three cases, teaching first for three. All foreground cases were reserved as one burst. After release a new ordinary request arrived during an actual in-flight compiler call."}],
        "sources":["run.json","totals.json"],"overview":{"purpose":desc,"architecture":"One GPU slot, one background acquisition worker and a separate durable study store.",
        "baseline":"Independent Inkling calls with identical supplied evidence.","candidate":"The teacher returns after a durable handoff. The worker qualifies and persists pathways.",
        "result":f"{sum(c['correct'] for c in cases)}/6 cases passed both teacher checks and served a correct repeat without Inkling.","limits":"One observation per case and arm. Queuing removes work from the response path. A model call already running on the single GPU can still delay a foreground arrival."}})


if __name__=="__main__":
    main()
