"""Supplemental resource profiling and a separately identified native budget sensitivity."""
import argparse
import datetime as dt
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import time
import tracemalloc

from moc_client import native_control
from moc_core import CalendarMoC

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "benchmarks/moc-calendar-v1.json"
ANCHORS = {"NY-TYO", "NY-LAX"}


def rss_kib(pid="self"):
    status = Path(f"/proc/{pid}/status").read_text().splitlines()
    return {k: int(next(line.split()[1] for line in status if line.startswith(k + ":"))) for k in ("VmRSS", "VmHWM")}


def profile_steady(case):
    instant = dt.datetime.fromisoformat(case["instant"])
    gc.collect()
    before = rss_kib()
    tracemalloc.start()
    initial, _ = tracemalloc.get_traced_memory()
    engine = CalendarMoC()
    gc.collect()
    trained, fit_peak = tracemalloc.get_traced_memory()
    rss_fit = rss_kib()
    artifact = engine.fingerprint
    for _ in range(256):
        engine.run(case["prompt"], instant)
    gc.collect()
    warmed, exposure_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_end = rss_kib()
    stages = {}
    for _ in range(128):
        run = engine.run(case["prompt"], instant)
        for stage in run["stages"]:
            stages.setdefault(stage["name"], []).append(stage["elapsed_us"])
    return {"method": "Fresh Python process, module imports before accounting; traced Python allocations from construction and 256 exposures to one previously unseen supported query; gc.collect before readings. Instrumentation disabled before 128 stage timing trials on the same five-primitive graph. Stage timers include the adjacent setup and creating telemetry fields.",
            "python_version": platform.python_version(), "core_sha256": hashlib.sha256((ROOT / "scripts/moc_core.py").read_bytes()).hexdigest(),
            "artifact_sha256": artifact, "same_after_exposure": artifact == engine.fingerprint,
            "fixture_id": case["id"], "python_retained_delta_bytes": {"after_fit": trained-initial, "after_256_queries": warmed-initial},
            "python_peak_bytes": {"during_fit":fit_peak, "through_256_queries":exposure_peak},
            "process_kib": {"before_fit":before, "after_fit":rss_fit, "after_256_queries":rss_end},
            "stage_median_us": {name:statistics.median(v) for name,v in stages.items()},
            "stage_observations_us": stages,
            "scope": "Fixed frozen graph in Python. Does not measure lookup scaling as capability count increases."}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--memory-output", type=Path)
    ap.add_argument("--native-output", type=Path, help="Record the two predefined prompts with max_tokens=1024.")
    args = ap.parse_args()
    if not args.memory_output and not args.native_output:
        ap.error("Choose a resource profile or a native budget sensitivity.")
    cases = json.loads(FIXTURE.read_text())["cases"]
    if args.memory_output:
        with args.memory_output.open("x") as f:
            json.dump(profile_steady(cases[0]),f,indent=2,ensure_ascii=False); f.write("\n")
    if args.native_output:
        record = {"utc":dt.datetime.now(dt.timezone.utc).isoformat(), "max_tokens":1024,
                  "selection":"Two public anchor cases. Post-hoc sensitivity prompted by primary control truncation. Same messages, clock, sampling policy and ordinary route. Single measurements outside primary timing distribution.",
                  "samples":[]}
        with args.native_output.open("x") as f:
            for c in cases:
                if c["id"] not in ANCHORS: continue
                t = time.perf_counter_ns()
                r=native_control(c["prompt"],dt.datetime.fromisoformat(c["instant"]),max_tokens=1024)
                record["samples"].append({"id":c["id"],"expected":c["expected"],"exact":r["answer"]==c["expected"],"wall_ms":(time.perf_counter_ns()-t)/1e6,"run":r})
            json.dump(record,f,indent=2,ensure_ascii=False);f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
