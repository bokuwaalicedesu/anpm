"""Run six previously published compound requests twice using a fresh local admission store."""
import argparse
from contextlib import closing
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import tempfile
import time
from urllib.request import build_opener, ProxyHandler
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from inkling import NoRedirect, save_report
from moc_client import ask_moc
from moc_live_router import load_live_router
from moc_task_router import load_router
from path_native_client import DEFAULT_URL, STATE


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "benchmarks/moc-task-compounds-v1.json"
CASES_SHA = "2865e7013e2e0206218dfd0de8ae6bdf4ddb5fa477c5e9f5c0ea508165468b41"
CLOCK = "2026-12-07T12:00:00+00:00"
TITLES = {
    "fresh-01": "Price eight bags of oats",
    "fresh-05": "Read and explain an oven dial",
    "fresh-06": "Convert 175 °C and explain the calculation",
    "fresh-09": "Build a page from a museum sketch",
    "fresh-11": "Create a ticket with tomorrow’s weekday in Seoul",
    "fresh-13": "Read a radio panel and log the difference",
}
INPUT_GAPS = {
    "fresh-01": "No current price feed, merchant, or quote was supplied.",
    "fresh-05": "The oven-dial image is absent.",
    "fresh-09": "The museum sketch is absent.",
    "fresh-13": "The radio-panel image and its scale readings are absent.",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def progress(**message):
    print(json.dumps(message, ensure_ascii=False), flush=True)


def environment():
    base_url = os.environ.get("ANPM_NATIVE_URL", DEFAULT_URL).rstrip("/")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(base_url + "/props", timeout=5) as response:
        props = json.load(response)
    if props.get("anpm_runtime") != "inkling-observer-v1":
        raise RuntimeError("Start the local ordinary-inference service with scripts/launch-path-desktop.sh --server-only.")
    model = Path(props["model_path"])
    with model.open("rb") as stream:
        model_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    gpu = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                                   "--format=csv,noheader"], text=True).strip()
    return {"model": str(model), "model_sha256": model_sha, "gpu": gpu, "python": platform.python_version(),
            "kernel": platform.release(), "cpu": next(line.split(":", 1)[1].strip() for line in
                Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")),
            "endpoint": base_url, "server": {k: props.get(k) for k in
                    ("anpm_runtime", "build_info", "total_slots", "model_alias", "model_ftype", "modalities")},
            "server_context": props.get("default_generation_settings", {}).get("n_ctx"),
            "task_bank_sha256": load_router().digest, "calendar_bank_sha256": load_live_router().fingerprint,
            "code_sha256": {name: sha((ROOT / "scripts" / name).read_bytes()) for name in
                            ("bench-skill-pairs.py", "moc_client.py", "moc_task_router.py", "moc_admission.py",
                             "path_native_client.py")}}


def state_size(path):
    count = 0
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='procedures'").fetchone():
                count = db.execute("SELECT COUNT(*) FROM procedures").fetchone()[0]
    return {"procedures": count, "database_bytes": sum(p.stat().st_size for p in
             (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")) if p.is_file())}


def grade(case_id, run):
    answer = run["answer"] or ""
    native = run.get("native")
    finished = native is None or native["finish_reason"] == "eos"
    if case_id in INPUT_GAPS:
        return {"label": "Missing input", "pass": None, "rule": INPUT_GAPS[case_id]}
    if case_id == "fresh-06":
        # Check the unit-qualified number and arithmetic explanation in the visible answer.
        flat = answer.casefold().replace("*", "").replace("×", "x").replace("\\", "")
        values = re.findall(r"(?<![\w.+-])([-+]?\d+(?:\.\d+)?)\s*(?:°\s*|degrees?\s+)?f(?:ahrenheit)?\b", flat)
        number_ok = bool(values) and all(float(value) == 347 for value in values)
        method_ok = (bool(re.search(r"(?:9\s*/\s*5|\b1\.8\b)", flat)) and
                     bool(re.search(r"(?:\+\s*32\b|add(?:ed|ing)?\s+32\b)", flat)))
        valid = finished and number_ok and method_ok
        return {"label": "Pass" if valid else "Failed check", "pass": valid,
                "rule": "Completed answer reports 347 °F with the 9/5 or 1.8 factor and adding 32.",
                "finished": finished, "unit_qualified_values": values, "explains_formula": method_ok}
    day = (dt.datetime.fromisoformat(CLOCK).astimezone(ZoneInfo("Asia/Seoul")).date()
           + dt.timedelta(days=1)).strftime("%A")
    displayed = []
    for fragment in re.findall(r"<svg\b[^>]*>.*?</svg\s*>", answer, re.I | re.S):
        try:
            svg = ET.fromstring(fragment)
        except ET.ParseError:
            continue
        for node in svg.iter():
            if node.tag.split("}")[-1] == "text":
                displayed.append("".join(node.itertext()))
    valid = finished and any(re.search(r"\b" + day + r"\b", text, re.I) for text in displayed)
    return {"label": "Pass" if valid else "Failed check", "pass": valid,
            "rule": f"Completed answer contains well-formed SVG with {day} in a text element.",
            "finished": finished, "svg_text": displayed}


def verify_native(run):
    native = run["native"]
    engine = native["native"]
    timings = native["engine_timings"]
    ids = engine["prompt_ids"]
    if native["mode"] != "control" or engine["route"] != "inkling" or engine["recorded"]:
        raise ValueError("Unexpected native mode, route or recorded path")
    if timings["cache_n"] != 0 or run["prompt_rows"] != len(ids) or timings["prompt_n"] != len(ids):
        raise ValueError(f"Prompt cache or incomplete prefill on {run['prompt']}")
    return {"rendered_sha256": sha(native["rendered_prompt"].encode()),
            "prompt_ids_sha256": sha(json.dumps(ids, separators=(",", ":")).encode()),
            "output_ids_sha256": sha(json.dumps([row["token_id"] for row in native["tokens"]],
                                               separators=(",", ":")).encode()),
            "cache_n": timings["cache_n"], "finish_reason": native["finish_reason"]}


def observe(row, db_path, phase):
    start = time.perf_counter_ns()
    run = ask_moc(row["prompt"], desktop_clock=CLOCK, admissions_path=db_path, save=False)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if run.get("route") == "error":
        raise RuntimeError(f"Inference failed: {run['stages'][-1]}")
    if phase == 1 and run["route"] != "inkling":
        raise ValueError("A first encounter unexpectedly skipped ordinary Inkling")
    if run["route"] == "inkling":
        native = verify_native(run)
        returned = "Inkling" if phase == 1 else "Inkling fallback"
    elif (run["route"] == "moc" and run["admission"]["decision"] == "hit" and run["accepted"]
          and run["prompt_rows"] == run["decode_rows"] == 0 and "native" not in run):
        native = None
        returned = "ANPM skill"
    else:
        raise ValueError("Cannot verify the answering route")
    return {"elapsed_ms": run["ordinary_wall_ms"] if phase == 1 else elapsed,
            "full_request_ms": elapsed, "ordinary_wall_ms": run.get("ordinary_wall_ms"),
            "route": returned, "positions": run["prompt_rows"] + run["decode_rows"],
            "grade": grade(row["id"], run), "native_check": native, "trace": run}


def complete(report):
    rows = report["cases"]
    for row in rows:
        a, b = row["baseline"]["native_check"], row["candidate"]["native_check"]
        if b and (a["prompt_ids_sha256"] != b["prompt_ids_sha256"] or a["rendered_sha256"] != b["rendered_sha256"]):
            raise ValueError(f"Native fallback evaluated a different prompt on {row['id']}")
        row["same_native_output_ids"] = a["output_ids_sha256"] == b["output_ids_sha256"] if b else None
    summary = {key: {"sum_ms": sum(r[key]["elapsed_ms"] for r in rows),
                     "sum_positions": sum(r[key]["positions"] for r in rows),
                     "passed": sum(r[key]["grade"]["pass"] is True for r in rows),
                     "graded": sum(r[key]["grade"]["pass"] is not None for r in rows)} for key in ("baseline", "candidate")}
    summary["anpm_hits"] = sum(r["candidate"]["route"] == "ANPM skill" for r in rows)
    summary["first_encounters_sum_ms"] = sum(r["baseline"]["full_request_ms"] for r in rows)
    summary["position_avoidance_fraction"] = 1 - summary["candidate"]["sum_positions"] / summary["baseline"]["sum_positions"]
    return summary


def make_manifest(report):
    rows, s = report["cases"], report["summary"]
    before, after, hits = s["baseline"], s["candidate"], s["anpm_hits"]
    last_store = report["state"]["after_second"]
    method = [
        {"label": "Prompts", "value": "The six multi-action requests from the original 16-case follow-up, in their published order. Their wording is unchanged."},
        {"label": "First encounter", "value": "A new private database starts empty. For each prompt, Inkling answers on the first pass and ANPM may validate a procedure. The baseline timer covers the complete ordinary-model function. The first-encounter timer also includes routing and all admission work."},
        {"label": "Second encounter", "value": "Send the identical six requests again with the same database. Time the full ANPM-enabled call. Record which engine returns each answer and count evaluated Inkling positions."},
        {"label": "Input controls", "value": f"Clock fixed at {CLOCK}. Text-only desktop. No image attachments or current price feed. Greedy temperature 0, seed 42. The ordinary text budget is 1,024 output tokens; the clock-aware request uses 256."},
        {"label": "Cache controls", "value": "Native prompt caching disabled. Verify zero cached tokens, full prompt evaluation, and identical rendered text and prompt IDs for every pair of neural calls. The observer-only native build has replay disabled."},
        {"label": "Answer checks", "value": "Check the temperature and its conversion formula. For the ticket, parse SVG and look for the next Seoul weekday inside a text element. Keep the other four ungraded because their referenced inputs were absent."},
        {"label": "Environment", "value": f'{report["environment"]["gpu"]}; {report["environment"]["cpu"]}; Python {report["environment"]["python"]}; {report["environment"]["kernel"]}.'},
        {"label": "Limits", "value": "Each arm has one observation per prompt, in fixed order on an already loaded model. Different tasks have different output lengths. Positions count forward-pass rows and do not measure FLOPs."},
    ]
    metrics = [
        {"label": "Answered by a validated skill", "value": f"{hits}/6", "scope": "Second encounters; the remaining requests used ordinary Inkling."},
        {"label": "Time across all six", "value": f'{before["sum_ms"]/1000:.3f} s → {after["sum_ms"]/1000:.3f} s', "scope": "First ordinary calls, then all work in the second pass. One observation per case."},
        {"label": "Full first encounters", "value": f'{s["first_encounters_sum_ms"]/1000:.3f} s', "scope": "Includes the six first ordinary calls plus routing and acquisition."},
        {"label": "Inkling positions evaluated", "value": f'{before["sum_positions"]:,} → {after["sum_positions"]:,}', "scope": "Measured prefill plus decode positions across all six."},
        {"label": "Position reduction", "value": f'{s["position_avoidance_fraction"]:.1%}', "scope": "Relative difference for this exact panel; excludes CPU work and does not establish FLOPs."},
        {"label": "Machine-checked outcomes", "value": f'{before["passed"]}/{before["graded"]} → {after["passed"]}/{after["graded"]}', "scope": "Only the temperature and weekday-ticket cases have specified answer checks."},
        {"label": "Admission store on disk", "value": f'0 → {last_store["database_bytes"]:,} B', "scope": f'Fresh database before pass one; {last_store["procedures"]} admitted procedure(s) after pass two.'},
    ]
    overview = {
        "purpose": "When the same six complex requests arrive again, which ones can ANPM answer from an admitted skill, and how long does each take?",
        "architecture": "The trained clause router describes requested tasks. A separate skill checks the complete request and binds its numeric input. Inkling supplies the first answer. A validated program can then execute on new numeric inputs.",
        "baseline": "First encounter. Ordinary Inkling produces the response. The time in the first column covers the full model-client call. The case details also show the total first encounter including validation.",
        "candidate": "Second encounter. The whole application request is timed, including routing, database lookup and the answer from the skill or Inkling.",
        "method": "Run the six known compound prompts in order, twice, on the same warm server. Use a fixed clock and an initially empty private admission database. Compare each prompt only with itself.",
        "result": f"ANPM served {hits} of six repeated requests; {6-hits} went back to Inkling. Across the six prompts, the first ordinary calls took {before['sum_ms']/1000:.2f} s and the second full calls took {after['sum_ms']/1000:.2f} s.",
        "limits": "Four prompts lack a required image or live price. These runs measure real response time; their answers have no verifiable task ground truth. Single timings do not establish typical speed.",
    }
    pairs, cases = [], []
    for row in rows:
        a, b = row["baseline"], row["candidate"]
        pair = {"id": row["id"], "name": row["name"]}
        for side in ("baseline", "candidate"):
            obs = row[side]
            pair[side] = {"elapsed_ms": obs["elapsed_ms"], "route": obs["route"],
                          "positions": obs["positions"], "grade": obs["grade"]["label"]}
        pairs.append(pair)
        cases.append({"name": row["name"], "group": "All six first and second encounters",
                      "expected": b["grade"]["rule"], "predicted": b["trace"]["answer"],
                      "correct": b["grade"]["pass"], "outcome": b["grade"]["label"],
                      "details": {"prompt": row["prompt"], "case_id": row["id"],
                                  "first_answer": a["trace"]["answer"], "first_grade": a["grade"],
                                  "first_engine_time_ms": a["elapsed_ms"],
                                  "first_encounter_total_ms": a["full_request_ms"],
                                  "first_other_work_ms": a["full_request_ms"] - a["elapsed_ms"],
                                  "first_admission": a["trace"]["admission"],
                                  "second_answer": b["trace"]["answer"], "second_grade": b["grade"],
                                  "second_route": b["route"], "second_total_ms": b["elapsed_ms"],
                                  "second_admission": b["trace"]["admission"],
                                  "executed_program": b["trace"]["program"],
                                  "same_native_output_ids": row["same_native_output_ids"],
                                  "first_native_checks": a["native_check"], "second_native_checks": b["native_check"]}})
    return {"schema": "anpm.desktop-study.v1", "iteration": "teacher-first", "rerun_key": "six-pairs",
            "title": "Six requests before and after skill admission", "description": overview["purpose"],
            "arm_names": ["First · normal Inkling", "Second · ANPM enabled"], "overview": overview,
            "method": method, "metrics": metrics, "cases": cases, "pairs": pairs, "sources": ["paired.json"]}


def run_study(out):
    raw_cases = CASES.read_bytes()
    if sha(raw_cases) != CASES_SHA:
        raise ValueError("The original six-prompt corpus has changed")
    rows = [r for r in json.loads(raw_cases)["fresh"] if len(r["labels"]) > 1]
    if [row["id"] for row in rows] != list(TITLES):
        raise ValueError("Unexpected six-prompt panel")
    out.mkdir(parents=True, exist_ok=True)
    if (out / "desktop-study.json").exists():
        raise FileExistsError(f"A published study already exists in {out}. Choose a new output directory.")
    journal = out / "paired.json"
    # Reserve before measurement so a rerun never replaces old evidence.
    with journal.open("x") as stream:
        json.dump({"status": "starting"}, stream)
    report = {"schema": "anpm.six-skill-pairs.v1", "status": "running",
              "started_utc": dt.datetime.now(dt.UTC).isoformat(), "cases_sha256": CASES_SHA,
              "fixture_clock": CLOCK, "sampling": {"temperature": 0, "seed": 42, "cache_prompt": False,
                                                    "order": "full first pass, then full second pass"},
              "cases": [{**row, "name": TITLES[row["id"]]} for row in rows], "state": {}}
    try:
        report["environment"] = environment()
        with tempfile.TemporaryDirectory(prefix="anpm-six-pairs-") as tmp:
            path = Path(tmp) / "admission.sqlite3"
            report["state"]["initial"] = state_size(path)
            for phase, side, state_key in ((1, "baseline", "after_first"), (2, "candidate", "after_second")):
                for i, row in enumerate(report["cases"], 1):
                    progress(event="case", **{"pass": phase}, index=i, total=len(rows), id=row["id"], name=row["name"])
                    row[side] = observe(row, path, phase)
                    save_report(journal, report)
                report["state"][state_key] = state_size(path)
            report["summary"] = complete(report)
        report.update(status="complete", finished_utc=dt.datetime.now(dt.UTC).isoformat())
        save_report(journal, report)
        save_report(out / "desktop-study.json", make_manifest(report))
    except BaseException as exc:
        report.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        save_report(journal, report)
        raise
    progress(event="complete", path=str(out), summary=report["summary"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, required=True, help="New results directory, e.g. /tmp/anpm-pairs-1")
    args = ap.parse_args()
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "six-pairs.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            ap.error("Another six-request comparison is using this machine.")
        run_study(args.output.resolve())


if __name__ == "__main__":
    main()
