"""Retry the two frozen six-case percentage panels on an uncapped local Inkling server."""
import argparse
import hashlib
import json
import runpy
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request

from inkling import save_report
from moc_percentage import checked_teacher
from moc_percentage_policy import PERCENT_POLICY

ROOT = Path(__file__).resolve().parents[1]
PREVIOUS = ROOT / "docs/experiments/2026-12-07-ram-pathways/runtime.json"
TRIAL = runpy.run_path(str(ROOT / "scripts/bench-ram-pathways.py"))
POLICY = ("Answer the user's request directly. This is a text conversation without a connected "
          "live-data tool or an image attachment. If necessary inputs are missing, identify them." + PERCENT_POLICY)


def publish(result, dest):
    panels = {}
    for panel in ("known", "fresh"):
        rows = [r for r in result["cases"] if r["panel"] == panel]
        panels[panel] = (sum(r["old_pass"] for r in rows), sum(r["pass"] for r in rows))
    metrics = [{"label": p.capitalize() + " eligible", "value": f"{a}/6 → {b}/6",
                "scope": "Correct leading value and unit at end of generation"} for p,(a,b) in panels.items()]
    for field, label in (("old_ms","Inkling only · earlier cap"), ("ms","Inkling only · full context")):
        times=[r[field] for r in result["cases"]]
        metrics.append({"label":label, "value":f"{sum(times)/1000:.2f} s total",
                        "scope":f"{len(times)} ordinary requests, median {statistics.median(times)/1000:.3f} s."})
    study = {"schema": "anpm.desktop-study.v1", "iteration": "control", "title": "Can Inkling finish all six percentage questions?",
             "description": "Retry both six-question panels on the same GGUF with the entire available context.",
             "arm_names": ["Inkling only · 1,024-token cap", "Inkling only · full context"],
             "overview": {"purpose": "Can more decoding room recover a missing answer?",
                "architecture": "Ordinary, local Inkling inference on both arms. The percentage graph is outside both timers.",
                "baseline": "Use the archived ordinary Inkling observations from the paired graph trial.",
                "candidate": "One greedy request per original prompt on the high-context endpoint. Stop at EOS or context exhaustion.",
                "method": "Grade the leading quantity and unit against the frozen numerical annotations. Check the worked equation separately.",
                "result": " · ".join(f"{p.capitalize()} {a}/6 → {b}/6" for p,(a,b) in panels.items()),
                "limits": "Single observations. Context size, server build/launch and KV configuration can affect generation. Time differences cannot be attributed solely to token budget."},
             "metrics": metrics,"cases": [],"pairs": [],"method": [],"sources":["percentage-budget.json"]}
    for row in result["cases"]:
        def arm(ms, ok, positions):
            return {"route_kind":"inkling_only","route":"Inkling only","elapsed_ms":ms,
                    "timing_scope":"Full ordinary request","positions":positions,
                    "grade":"Correct value and unit" if ok else "No passing answer"}
        study["pairs"].append({"name":row["id"] + " · " + row["prompt"],"id":row["id"],"prompt":row["prompt"],
            "baseline":arm(row["old_ms"],row["old_pass"],row.get("old_positions")),
            "candidate":arm(row["ms"],row["pass"],None)})
        study["cases"].append({"name":row["id"],"group":row["panel"],"expected":row["expected_value"]+" "+row["expected"]["unit"],
            "predicted":row["answer"],"correct":row["pass"],"details":{"prompt":row["prompt"],"earlier_route":"Inkling only","new_route":"Inkling only",
                "first_answer":row["old_answer"],"second_answer":row["answer"],"earlier_answer":row["old_answer"],
                "stop":row["finish"],"usage":row["usage"],"worked_equation_check":row["equation_check"],
                "matched_rendered_input":row["matched_rendered_input"],"earlier_ms":row["old_ms"],"elapsed_ms":row["ms"]}})
    for key in ("baseline","candidate","method","limits"):
        study["method"].append({"label":key.capitalize(),"value":study["overview"][key]})
    save_report(dest / "desktop-study.json",study)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://127.0.0.1:18773")
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()
    client = build_opener(ProxyHandler({}))
    url = args.url.rstrip("/")
    with client.open(url + "/props",timeout=12) as f:
        props = json.load(f)
    old = json.loads(PREVIOUS.read_bytes())
    model = Path(props["model_path"])
    with model.open("rb") as f:
        model_sha = hashlib.file_digest(f,"sha256").hexdigest()
    if model_sha != old["environment"]["model_sha256"]:
        raise ValueError("Unexpected model")
    args.output.mkdir(parents=True,exist_ok=True)
    output = args.output / "percentage-budget.json"
    with output.open("x") as f:
        f.write('{"status":"starting"}\n')
    settings = props["default_generation_settings"]
    report = {"status":"running","started_utc":datetime.now(timezone.utc).isoformat(),"cases":[],
              "model":str(model),"gguf_sha256":model_sha,"service_context":settings["n_ctx"],
              "runtime":props.get("build_info"),"policy":POLICY,"max_tokens":-1,"original_source":str(PREVIOUS.relative_to(ROOT))}
    for case in old["cases"]:
        if not case["expected"]:
            continue
        body={"messages":[{"role":"system","content":POLICY},{"role":"user","content":case["prompt"]}],
              "temperature":0,"seed":42,"max_tokens":-1,"stream":False,"cache_prompt":False,"verbose":True,
              "model":props["model_alias"],"chat_template_kwargs":{"anpm_clock_supplied": True}}
        start=time.perf_counter()
        req=Request(url+"/v1/chat/completions",json.dumps(body).encode(),{"Content-Type":"application/json"})
        with client.open(req,timeout=1800) as f:
            response=json.load(f)
        wall=1000*(time.perf_counter()-start)
        choice=response["choices"][0]
        answer=choice["message"].get("content") or ""
        expected=case["expected"]
        try:
            checked_teacher(answer,expected)
            proof="passed"
        except (ValueError, SyntaxError, ArithmeticError) as exc:
            proof=str(exc)
        visible_ok=TRIAL["grade_text"](answer,expected) and choice["finish_reason"]=="stop"
        previous=case["direct"]
        rendered=response.get("__verbose",{}).get("prompt")
        same=(hashlib.sha256(rendered.encode()).hexdigest()==case["native_checks"]["ordinary"]["rendered_sha256"]
              if isinstance(rendered,str) else None)
        row={"id":case["id"],"panel":case["panel"],"prompt":case["prompt"],"expected":expected,
             "expected_value":case["expected_value"],"answer":answer,"usage":response["usage"],"ms":wall,
             "engine_timings":response.get("timings"),"finish":choice["finish_reason"],"pass":bool(visible_ok),
             "equation_check":proof,"matched_rendered_input":same,"old_answer":previous["answer"],
             "old_finish":previous["finish_reason"],"old_ms":previous["elapsed_ms"],"old_positions":previous["positions"],
             "old_pass":bool(case["direct_surface_grade"] and previous["finish_reason"]=="eos")}
        report["cases"].append(row)
        save_report(output,report)
        print(row["id"],row["pass"],row["usage"]["completion_tokens"],row["finish"],flush=True)
    report.update(status="complete",finished_utc=datetime.now(timezone.utc).isoformat())
    save_report(output,report)
    publish(report,args.output)


if __name__ == "__main__":
    main()
