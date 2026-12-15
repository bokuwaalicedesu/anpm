"""Time a production request and matched Inkling-only controls on disposable memory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
import moc_client
from inkling import save_report
from moc_admission import ram_admission_store
from moc_conversation import InventoryConversation

CASE_IDS = ("F03", "F23", "U3", "S1")
REFERENCE = "2026-12-13T07:10:00+00:00"
PANEL_SHA = "6e97501e0a06ef49efd261a04e66338d6034a6508c2563e3519775a5a9a68cbf"


def compact(run):
    keys = ("id", "route", "reason", "answer", "elapsed_ms", "finish_reason", "prompt_rows",
            "decode_rows", "response_model", "engine_timings", "teacher_adapter", "token_budget")
    result = {k: run[k] for k in keys if k in run}
    if run.get("rendered_prompt"):
        result["native_input_sha256"] = hashlib.sha256(run["rendered_prompt"].encode()).hexdigest()
    return result


def measure(case, store):
    native = moc_client.native_control
    calls = []

    def observed(*args, **kwargs):
        started = time.perf_counter_ns()
        value = native(*args, **kwargs)
        calls.append((args, kwargs, compact(value), (time.perf_counter_ns()-started)/1e6))
        return value

    started = time.perf_counter_ns()
    with patch.object(moc_client, "native_control", observed):
        result = moc_client.ask_moc(case["prompt"], instant=REFERENCE, admissions_path=store,
                                    grounded=True, conversation=InventoryConversation(), save=False)
    elapsed = (time.perf_counter_ns()-started)/1e6
    out = {"id":case["id"], "title":case["title"], "prompt":case["prompt"],
           "foreground_wall_ms":elapsed, "route":result.get("route"), "answer":result.get("answer"),
           "request":compact(result), "native_calls":[c[2] | {"caller_wall_ms":c[3]} for c in calls],
           "teacher_positions":sum(c[2]["prompt_rows"]+c[2]["decode_rows"] for c in calls)}
    if len(calls) == 1 and case["id"] != "S1":
        args, kwargs, _, _ = calls[0]
        bypass = []
        for _ in range(2):
            started = time.perf_counter_ns()
            control = native(*args, **kwargs)
            bypass.append(compact(control) | {"caller_wall_ms":(time.perf_counter_ns()-started)/1e6})
        digests = [calls[0][2]["native_input_sha256"], *(b["native_input_sha256"] for b in bypass)]
        if len(set(digests)) != 1:
            raise ValueError("Different rendered model inputs in the paired timing control")
        out.update(bypass_warmup=bypass[0], bypass_scored=bypass[1])
    elif case["id"] != "S1":
        out["control_reason"] = f"Observed {len(calls)} native calls; no single matching fallback call."
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Frozen post-first32 store")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path to preserve the original observations")
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        parser.error("Launch using with-training-ram.py")
    os.environ.update(ANPM_TEACHER_ADAPTER="native", ANPM_NATIVE_URL="http://127.0.0.1:18769",
                      ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off")
    panel = (HERE / "evaluation/panel.json").read_bytes()
    if hashlib.sha256(panel).hexdigest() != PANEL_SHA or not any(args.snapshot.glob("*.apm")):
        parser.error("Expected the frozen fresh panel and a populated post-training store")
    cases = {c["id"]:c for c in json.loads(panel)}
    report = {"schema":1,"sample":list(CASE_IDS), "rows":[], "snapshot":str(args.snapshot),
              "reference_instant":REFERENCE, "panel_sha256":PANEL_SHA, "prompt_cache":False,
              "method":"Independent scratch copy per request, native fallback observed once, identical native request twice with the second scored. Never train the personal store on evaluation cases."}
    moc_client._engine()
    for cid in CASE_IDS:
        with tempfile.TemporaryDirectory(prefix="anpm-route-") as directory:
            clone = Path(directory) / "pathways"
            shutil.copytree(args.snapshot, clone)
            result = measure(cases[cid], ram_admission_store(clone))
        report["rows"].append(result)
        save_report(args.output, report)
        print(cid,result["route"], round(result["foreground_wall_ms"]), flush=True)


if __name__ == "__main__":
    main()
