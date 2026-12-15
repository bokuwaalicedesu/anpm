"""Run genuine teacher-first and bypassed Inkling trials on the six grounded original requests."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys
from time import perf_counter_ns
from urllib.request import ProxyHandler, Request, build_opener

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
SUPPORTED = runpy.run_path(str(HERE / "bench-supported-six.py"))
GRADE = runpy.run_path(str(HERE / "grade-supported-six.py"))["grade"]
WRITE = SUPPORTED["write"]
PARAMS = {"temperature": 0, "seed": 42, "max_tokens": -1, "cache_prompt": False, "stream": False}
ARTIFACTS = {"fresh-09": ("html", "museum.html"), "fresh-11": ("svg", "ticket.svg"),
             "fresh-13": ("(?:javascript|js)", "radio.js")}
EVIDENCE_NAMES = {"fresh-01": "retail quote", "fresh-05": "oven image", "fresh-06": "prompt",
                  "fresh-09": "sketch image", "fresh-11": "clock", "fresh-13": "panel image"}
CHECKS = {"fresh-01": "Source, unit price, size and extended subtotal",
          "fresh-05": "Both temperature readings and explanation",
          "fresh-06": "Conversion result, Fahrenheit unit and conversion law",
          "fresh-09": "Working tab switching, displayed exhibits, offline page and control explanation",
          "fresh-11": "Calendar weekday in the answer and a visible weekday in rendered SVG",
          "fresh-13": "Both readings, signed difference and a working logger with changed numerical inputs"}


def milliseconds(start):
    return (perf_counter_ns() - start) / 1_000_000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    files = ["bench-grounded-pairs.py", "bench-supported-six.py", "grade-supported-six.py", "moc_grounded.py",
             "moc_grounded_compiler.py", "moc_grounded_ops.py", "moc_grounded_vision.py", "moc_graph_codec.py", "moc_ram.py", "report-grounded-pairs.py", "with-article-vision.sh"]
    return {name: digest(HERE / name) for name in files if (HERE / name).exists()}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def evidence_for(case, folder, instant, quote_path):
    key = case["id"]
    tools, observations = {}, []
    if key == "fresh-01":
        receipt = SUPPORTED["quote"](quote_path)
        observations.append(receipt)
        tools["quote"] = receipt
    elif key == "fresh-11":
        tools["instant"] = instant
        observations.append(SUPPORTED["tomorrow"](instant, "Asia/Seoul"))
    elif key in SUPPORTED["IMAGES"]:
        tools["image"] = folder / (SUPPORTED["IMAGES"][key] + ".png")
        observations.append({"attachment": tools["image"].name, "sha256": digest(tools["image"])})
    return tools, observations


def teacher_payload(alias, row, tools):
    system = "Complete the user's request directly. " + SUPPORTED["CONTRACTS"][row["id"]]
    user = row["prompt"]
    if "image" in tools:
        encoded = base64.b64encode(tools["image"].read_bytes()).decode("ascii")
        user = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + encoded}},
                {"type": "text", "text": user}]
    elif row["evidence"]:
        system += "\nEvidence supplied by the harness:\n" + json.dumps(row["evidence"], ensure_ascii=False)
    payload = {**PARAMS, "model": alias, "messages": [{"role":"system","content":system},
                                                     {"role":"user","content":user}]}
    return system, json.dumps(payload).encode()


def inkling(client, endpoint, alias, row, tools):
    system, body = teacher_payload(alias, row, tools)
    req = Request(endpoint + "/v1/chat/completions", body, {"Content-Type": "application/json"})
    before = perf_counter_ns()
    with client.open(req, timeout=2400) as f:
        result = json.load(f)
    choice = result["choices"][0]
    row.update(system=system, model_request_sha256=hashlib.sha256(req.data).hexdigest(),
               model_call_ms=milliseconds(before), usage=result["usage"], timings=result.get("timings"),
               answer=choice["message"].get("content") or "", finish=choice["finish_reason"])
    row["positions"] = row["usage"]["total_tokens"]


def extract_artifact(row, dest):
    pattern = ARTIFACTS.get(row["id"])
    if pattern:
        lang, filename = pattern
        fence = chr(96) * 3
        block = re.search(fence + lang + r"\s*\n(.*?)" + fence, row["answer"], re.S | re.I)
        if block:
            (dest / filename).write_text(block[1].strip() + "\n")
            row["artifact"] = filename


def qualify(row, store, binding, tools, browser, dest, endpoint, background_call):
    from moc_grounded import learn
    from moc_grounded_compiler import propose
    learning = perf_counter_ns()
    if binding is None:
        learned = {"admitted": False, "reason": "Request could not bind an unambiguous supported operation."}
    elif not row["grade"]["pass"]:
        learned = {"admitted": False, "reason": "Independent checks rejected the teacher answer."}
    else:
        row["compiler_attempts"] = []
        row["compiler_ms"] = 0
        row["compiler_positions"] = 0
        proposal_prompt = row["answer"]
        for attempt in range(2):
            graph, stats = background_call(propose, binding, proposal_prompt, endpoint)
            row["model_calls"] += 1
            row["compiler_ms"] += stats["elapsed_ms"]
            row["compiler_positions"] += stats["usage"]["total_tokens"]
            candidate_grades = []
            def check_candidate(candidate):
                candidate_out = dest / ("qualification-" + row["id"]) / str(attempt+1)
                candidate_out.mkdir(parents=True)
                probe = {"id":row["id"], "answer":candidate["answer"], "finish":"stop", "evidence":row["evidence"]}
                extract_artifact(probe, candidate_out)
                verdict = GRADE(browser, probe, candidate_out)
                candidate_grades.append({"answer":probe["answer"], "artifact":probe.get("artifact"),
                                         "grade":verdict, "nodes":candidate["nodes"]})
                return verdict["pass"]
            if graph and stats["finish"] == "stop":
                learned = learn(store, binding, row["answer"], verified=True, proposed_graph=graph,
                                validate_candidate=check_candidate, **tools)
            else:
                learned = {"admitted":False,"reason":"Compiler did not return a complete instruction graph."}
            row["compiler_attempts"].append({"proposed_graph": graph, "teacher": stats,
                                             "validation": learned, "candidate_behavior":candidate_grades})
            if learned["admitted"]:
                break
            proposal_prompt = (row["answer"] + "\nThe last proposed graph failed validation: " + learned["reason"]
                               + "\nRejected graph: " + json.dumps(graph))
        row["positions"] += row["compiler_positions"]
    row["learning_ms"] = milliseconds(learning) - row.get("compiler_ms",0)
    row["learning"] = learned
    if learned["admitted"]:
        row["reason"] = "No applicable stored graph. Inkling answered and the verified teacher evidence qualified a new pathway."
        row["route"] = "Inkling + pathway learning"
        row["route_kind"] = "teacher_learning"
    else:
        row["reason"] = row["gate_reason"] + ". " + (learned.get("reason") or "Teacher admission declined.")
        row["route"], row["route_kind"] = "ANPM → Inkling fallback", "fallback"


def process(case, pass_name, options, out, dest, store, browser, client, props, instant):
    direct = pass_name == "control"
    if not direct:
        from moc_grounded import bind, try_serve
    row = {"id": case["id"], "name": case["name"], "prompt": case["prompt"], "pass_name": pass_name,
           "started_utc": stamp(), "before": store.measure() if store is not None else None,
           "model_calls": 0, "positions": 0}
    start = perf_counter_ns()
    tools, row["evidence"] = evidence_for(case, out, instant, options.replay_quote)
    row["evidence_ms"] = milliseconds(start)
    lookup = perf_counter_ns()
    binding, hit = None, None
    if not direct:
        binding = bind(row["prompt"])
        hit, row["gate_reason"] = try_serve(store, binding, **tools)
    row["binding_and_graph_ms"] = milliseconds(lookup) if not direct else None
    row["binding"] = binding
    if hit is not None:
        row.update(answer=hit["answer"], execution=hit, finish="stop", reason="Bound the request and executed the admitted graph.")
        row["route"] = ("ANPM + OCR" if "image" in tools else "ANPM + retail quote" if "quote" in tools
                        else "ANPM + clock" if "instant" in tools else "ANPM only")
        row["route_kind"] = "anpm_only" if row["route"] == "ANPM only" else "anpm_evidence"
    else:
        row["model_calls"] = 1
        inkling(client, options.endpoint, props["model_alias"], row, tools)
        row["route"] = ("Inkling + vision" if "image" in tools else "Inkling + tools" if tools else "Inkling only")
        row["route_kind"] = "inkling_only" if not tools else "inkling_tools"
    extract_artifact(row, dest)
    row["answer_ready_ms"] = milliseconds(start)
    checking = perf_counter_ns()
    row["grade"] = GRADE(browser, row, dest)
    row["grade_ms"] = milliseconds(checking)
    row["elapsed_ms"] = row["answer_ready_ms"]
    if not direct and hit is None:
        qualify(row, store, binding, tools, browser, dest, options.endpoint,
                lambda fn, *args: fn(*args))
        row["elapsed_ms"] = milliseconds(start)
    elif direct:
        row["reason"] = "Bypass selected. Evidence went directly to Inkling; no router or ANPM store was opened."
    if hit is not None:
        # Outside the serving timer. This constructs only the control's input fingerprint.
        _, hypothetical_input = teacher_payload(props["model_alias"], row, tools)
        row["bypass_input_sha256"] = hashlib.sha256(hypothetical_input).hexdigest()
    row["after"] = store.measure() if store is not None else None
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default="http://127.0.0.1:18773")
    parser.add_argument("--mode", choices=("paired", "inkling-only", "persistent"), default="paired")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replay-quote", type=Path, help="Pin both requests to this archived retail quote receipt")
    opts = parser.parse_args()
    out = opts.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(p.name != "environment.json" for p in out.iterdir()):
        parser.error("Use an empty output directory for each run.")
    client = build_opener(ProxyHandler({}))
    with client.open(opts.endpoint + "/props", timeout=8) as f:
        props = json.load(f)
    if not props["modalities"]["vision"] or props["default_generation_settings"]["params"]["n_predict"] != -1:
        raise RuntimeError("This protocol requires the supported multimodal server with uncapped generation.")
    env = out / "environment.json"
    if not env.exists():
        import subprocess
        subprocess.run([sys.executable, str(HERE / "record-supported-six-env.py"), str(env),
                        "--endpoint", opts.endpoint], check=True)
    control = SUPPORTED["PAIRED"]
    prior = json.loads(control.read_bytes())
    SUPPORTED["prepare_images"](out)
    store = None
    phases = ("control",)
    if opts.mode == "paired":
        from moc_ram import RamAdmissions
        store = RamAdmissions(out / "pathways", sync_policy="always")
        assert not store.records()
        phases = ("first", "second")
    elif opts.mode == "persistent":
        from moc_admission import admission_store
        from moc_ram import RamAdmissions
        store = admission_store()
        if not isinstance(store, RamAdmissions):
            raise RuntimeError("Persistent mode requires the configured RAM store.")
        phases = ("persistent",)
    run = {"schema":"anpm.grounded-six.v1", "status":"running", "mode":opts.mode, "started_utc":stamp(),
           "source_sha256":sources(), "model":props["model_path"], "ctx":props["default_generation_settings"]["n_ctx"],
           "model_parameters":PARAMS, "seed_benchmark_sha256":digest(control), "server_build":props["build_info"],
           "clock_fixture":prior["fixture_clock"], "quote_mode":"pinned receipt" if opts.replay_quote else "live public feed per request",
           "checkpoint_location": str(store.path) if store is not None else None,
           "initial_memory":store.measure() if store is not None else None, "phases":{}}
    WRITE(out / "run.json", run)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(chromium_sandbox=True)
        run["offline_grader_browser"] = browser.version
        for phase in phases:
            dest = out / phase
            dest.mkdir()
            rows = run["phases"][phase] = []
            for index, case in enumerate(prior["cases"], start=1):
                print(json.dumps({"event":"case", "pass":phase.title(), "index":index,
                                  "total":len(prior["cases"]), "name":case["name"]}), flush=True)
                row = process(case, phase, opts, out, dest, store, browser, client, props, prior["fixture_clock"])
                rows.append(row)
                WRITE(out / "run.json", run)
                if row["id"] == "fresh-01":
                    WRITE(dest / "quote.json", row["evidence"][0])
                print(phase, row["id"], row["route"], row["grade"]["pass"],
                      f'{row["elapsed_ms"]:.3f} ms', flush=True)
        browser.close()
    run.update(status="complete", finished_utc=stamp(), final_source_sha256=sources())
    if store is not None:
        run["final_memory"] = store.measure()
        WRITE(out / "learned-graph.json", {"schema":"anpm.admission-snapshot.v1", "rows":store.records(), "memory":store.measure()})
    WRITE(out / "run.json", run)
    from moc_experiment_assets import collect_grounded_assets
    collect_grounded_assets(out, run["phases"])
    from subprocess import run as launch
    launch([sys.executable, str(HERE / "report-grounded-pairs.py"), str(out)], check=True)


if __name__ == "__main__":
    main()
