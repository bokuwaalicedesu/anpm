"""Compare cold-path learning, exact native replay and the same binary's ordinary decode."""

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from inkling import DATA, MODEL, gpu_sample, owned_listener
from path_native_client import ask


TOKYO = ZoneInfo("Asia/Tokyo")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def hash_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def command(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=20)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def environment(pid, model):
    proc = Path(f"/proc/{pid}")
    args = (proc / "cmdline").read_bytes().decode().strip("\0").split("\0")
    executable = (proc / "exe").resolve(strict=True)
    settings = {}
    for var in (proc / "environ").read_bytes().split(b"\0"):
        key, _, val = var.partition(b"=")
        if key in (b"ANPM_STORE", b"ANPM_PROFILE", b"ANPM_EVENTS", b"TZ"):
            settings[key.decode()] = val.decode(errors="replace")
    tree = DATA / "src/llama.cpp"
    git = ["git", "-C", str(tree)]
    paths = command(git + ["ls-files", "-m", "-o", "--exclude-standard"]).splitlines()
    mapped = set()
    for line in (proc / "maps").read_text().splitlines():
        cols = line.split(maxsplit=5)
        if len(cols) == 6 and cols[5].startswith(str(DATA / "build") + "/") and ".so" in cols[5]:
            lib = Path(cols[5])
            if lib.is_file():
                mapped.add(lib)
    cache_path = executable.parent.parent / "CMakeCache.txt"
    cmake = []
    if cache_path.exists():
        keys = ("CMAKE_BUILD_TYPE:", "CMAKE_CXX_COMPILER:", "CMAKE_CUDA_COMPILER:",
                "CMAKE_CUDA_ARCHITECTURES:", "GGML_CUDA:", "GGML_NATIVE:")
        cmake = [line for line in cache_path.read_text().splitlines() if line.startswith(keys)]
    return {
        "kernel": platform.release(), "architecture": platform.machine(), "python": sys.version,
        "distro": platform.freedesktop_os_release().get("PRETTY_NAME"),
        "cpu": next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                     if line.startswith("model name")), None),
        "visible_cpu_count": os.cpu_count(),
        "wsl_mem_total_kib": int(Path("/proc/meminfo").read_text().splitlines()[0].split()[1]),
        "gpu_and_driver": command(["/usr/lib/wsl/lib/nvidia-smi", "--id=0",
                                   "--query-gpu=name,driver_version,memory.total", "--format=csv"]),
        "server_pid": pid, "server_executable": str(executable), "server_argv": args,
        "server_anpm_settings": settings,
        "experiment_source_sha256": {name: hash_file(Path(__file__).with_name(name)) for name in
                                     ("bench-native-path.py", "path_native_client.py", "inkling.py")},
        "build_options": cmake, "binary_sha256": hash_file(executable),
        "loaded_native_libraries": {str(lib): hash_file(lib) for lib in sorted(mapped)},
        "engine_git_head": command(git + ["rev-parse", "HEAD"]),
        "engine_modified_sources": {name: hash_file(tree / name) if (tree / name).is_file() else None for name in paths},
        "model_path": str(model), "model_bytes": model.stat().st_size,
        "clock": "time.perf_counter_ns (client); WSL kernel clock",
    }


def footprint(pid, store):
    lines = Path(f"/proc/{pid}/status").read_text().splitlines()
    fields = {line.split(":")[0]: int(line.split()[1]) for line in lines
              if line.split(":")[0] in ("VmRSS", "VmHWM", "RssAnon", "RssFile", "RssShmem")}
    # A snapshot directory may hold several path files; stat its regular files only.
    files = sorted(p for p in store.rglob("*") if p.is_file()) if store.is_dir() else [store] if store.is_file() else []
    return {"utc": utc_now(), "process_kib": fields, "gpu_device": gpu_sample(),
            "store_path": str(store), "store_files": len(files), "store_file_bytes": sum(p.stat().st_size for p in files),
            "store_allocated_bytes": sum(p.stat().st_blocks * 512 for p in files)}


def date_in_answer(answer, day):
    months = "(?:" + day.strftime("%B") + "|" + day.strftime("%b") + r"\.?)"
    d = str(day.day) + "(?:st|nd|rd|th)?"
    year = str(day.year)
    patterns = [r"\b" + re.escape(day.isoformat()) + r"\b", rf"\b{months}\s+{d},?\s+{year}\b",
                rf"\b{d}\s+{months},?\s+{year}\b"]
    return bool(re.search(r"\b" + day.strftime("%A") + r"\b", answer, re.I)) and any(
        re.search(p, answer, re.I) for p in patterns)


def signature(run):
    return ([t["token_id"] for t in run["tokens"]], run["answer"], run["finish_reason"],
            run["rendered_prompt"], run["native"]["prompt_ids"])


def latency_stats(runs):
    times = sorted(r["elapsed_ms"] for r in runs)
    return {"n": len(times), "median_ms": statistics.median(times),
            "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
            "min_ms": times[0], "max_ms": times[-1]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pid", type=int, required=True, help="PID of the actual llama-server process")
    ap.add_argument("--store", type=Path, required=True, help="Measured snapshot file or dedicated store directory")
    ap.add_argument("--output", type=Path, required=True, help="New file for raw evidence and measurements")
    ap.add_argument("--namespace", default="default")
    ap.add_argument("--base-url", default=os.environ.get("ANPM_ARCHIVE_URL", "http://127.0.0.1:18770"))
    ap.add_argument("--model", type=Path, default=MODEL)
    ap.add_argument("--expected-date", type=dt.date.fromisoformat, help="For a fixed calendar fixture; default is the live Tokyo day")
    ap.add_argument("--repeats", type=int, default=20, help="Number of paired control/replay measurements")
    a = ap.parse_args()
    if a.repeats < 1:
        ap.error("--repeats must be positive")
    endpoint = urlsplit(a.base_url)
    if endpoint.hostname not in ("localhost", "127.0.0.1") or not owned_listener(a.pid, endpoint.port):
        ap.error("--pid must own the specified loopback server listener")
    day = a.expected_date or dt.datetime.now(TOKYO).date()
    prompt = "what day is today"
    report = {
        "schema": "anpm.native-date-pair.v1", "started_utc": utc_now(), "cli": sys.argv,
        "expected_date": day.isoformat(), "expected_weekday": day.strftime("%A"),
        "prompt": prompt, "namespace": a.namespace, "base_url": a.base_url,
        "request": {"temperature": 0, "seed": 42, "max_tokens": 256, "cache_prompt": False,
                    "stream": False, "return_tokens": True, "verbose": True, "role": "user"},
        "method": {
            "sequence": "Unrelated ordinary warmup, first date through Inkling and recording, immediate repeat through ANPM, alternating ordinary/replay pairs, then changed punctuation.",
            "warmup": "Bypass ANPM for the unrelated warmup; exclude it from the latency summaries. Model remains loaded throughout.",
            "control": "Ordinary decode on the same instrumented binary with explicit ANPM bypass and the same client options.",
            "latency": "Client elapsed_ms covers one complete native completion HTTP response; excludes file writes, vocabulary display lookup and memory sampling. Initial two requests also retain display labels.",
            "repetitions": a.repeats, "order": "Pairs alternate control-hit / hit-control.", "p95": "Nearest rank, ceil(0.95*n).",
            "memory": "Sample server /proc/PID/status and device-wide nvidia-smi outside timed calls. VmHWM is lifetime peak. RSS and GPU include the resident model, allocator and background load; graph logical bytes and snapshot file bytes measure different things.",
            "tracing": "Timing includes the instrumented server path and its enabled native event journal writes.",
            "scope": "One exact fully rendered recurring request on a warm model. Startup, approximate matches and partial-prefix handoff are outside this measurement.",
        },
        "samples": [], "memory": {}, "checks": {},
    }
    # Exclusive reservation protects previous evidence. Subsequent flushes replace only this run's report.
    with a.output.open("x", encoding="utf-8") as f:
        json.dump(report, f)

    def flush():
        tmp = a.output.with_name(a.output.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(a.output)

    def observe(key):
        report["memory"][key] = footprint(a.pid, a.store)
        flush()

    def submit(label, text, mode, show=False):
        run = ask(text, mode=mode, namespace=a.namespace, base_url=a.base_url, save=show, pieces=show)
        report["samples"].append({"case": label, "request_mode": mode, "run": run})
        flush()
        return run

    def check(name, value):
        report["checks"][name] = bool(value)
        if not value:
            raise ValueError("Benchmark check failed: " + name)

    try:
        report["environment"] = environment(a.pid, a.model)
        observe("before_warmup")
        warm = submit("unrelated_warmup", "What is seven plus eight? Reply with just the number.", "control")
        check("warmup_ordinary", warm["route"] == "inkling" and warm["prompt_rows"] > 0)
        observe("before_first_date")
        recorded = submit("first_date_record", prompt, "auto", True)
        observe("after_first_date")
        check("first_date_ordinary", recorded["route"] == "inkling" and recorded["prompt_rows"] > 0 and recorded["decode_rows"] > 0)
        check("first_date_started_empty", recorded["before"]["paths"] == 0)
        check("first_date_recorded_one_path", recorded["after"]["paths"] == 1)
        check("first_date_has_tokens_and_stop", bool(recorded["tokens"]) and recorded["finish_reason"] in ("eos", "stop"))
        check("first_date_calendar_correct", date_in_answer(recorded["answer"], day))
        check("first_date_matches_grounded_clock", day.isoformat() in recorded["rendered_prompt"])
        replayed = submit("second_date_replay", prompt, "auto", True)
        observe("after_second_date")
        check("second_date_native_hit", replayed["route"] == "anpm" and replayed["prompt_rows"] == replayed["decode_rows"] == 0)
        check("second_date_no_path_growth", replayed["after"] == recorded["after"])
        check("second_date_matches_output_stop_prompt_and_raw_ids", signature(recorded) == signature(replayed))
        ordinary, hits = [], []
        for i in range(a.repeats):
            order = ("control", "auto") if i % 2 == 0 else ("auto", "control")
            for mode in order:
                r = submit(f"pair_{i + 1:02d}_{mode}", prompt, mode)
                if mode == "control":
                    check(f"ordinary_{i+1}_ran_model", r["route"] == "inkling" and r["prompt_rows"] > 0 and r["decode_rows"] > 0)
                    ordinary.append(r)
                else:
                    check(f"repeat_{i+1}_no_neural_rows", r["route"] == "anpm" and r["prompt_rows"] == r["decode_rows"] == 0)
                    hits.append(r)
                check(f"pair_{i+1}_{mode}_matches", signature(r) == signature(recorded))
        observe("after_repetitions")
        check("ordinary_and_hits_preserved_single_path", hits[-1]["after"] == recorded["after"])
        ctrl, hit = latency_stats(ordinary), latency_stats(hits)
        report["summary"] = {
            "first_record_ms": recorded["elapsed_ms"], "second_hit_ms": replayed["elapsed_ms"],
            "first_over_second": recorded["elapsed_ms"] / replayed["elapsed_ms"],
            "warm_ordinary": ctrl, "warm_hit": hit, "ratio_of_warm_medians": ctrl["median_ms"] / hit["median_ms"],
            "first_ordinary_rows": {"prompt": recorded["prompt_rows"], "continuation": recorded["decode_rows"]},
            "second_hit_rows": {"prompt": replayed["prompt_rows"], "continuation": replayed["decode_rows"]},
            "graph_before_pair": recorded["before"], "graph_after_pair": replayed["after"],
            "sampled_tokens": len(recorded["tokens"]), "answer": recorded["answer"], "finish_reason": recorded["finish_reason"],
        }
        different = submit("changed_punctuation", prompt + "?", "auto")
        observe("after_negative_control")
        check("changed_effective_context_computes", different["rendered_prompt"] != recorded["rendered_prompt"]
              and different["route"] == "inkling" and different["prompt_rows"] > 0)
        check("changed_punctuation_calendar_correct", date_in_answer(different["answer"], day))
        check("second_path_recorded", different["after"]["paths"] == 2)
        # Read large checkpoint only after timing to avoid perturbing the measured runs.
        report["environment"]["model_sha256"] = hash_file(a.model)
        report["status"] = "passed"
    except BaseException as exc:
        report["status"] = "failed"
        report["failure"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        report["completed_utc"] = utc_now()
        flush()
    print(json.dumps(report["summary"], indent=2))
    print(a.output)


if __name__ == "__main__":
    main()
