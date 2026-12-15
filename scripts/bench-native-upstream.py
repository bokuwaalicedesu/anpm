"""Measure native llama.cpp with requested prompt cache off/on on an already warm server."""

import argparse
import datetime as dt
import hashlib
import json
import math
import statistics
from pathlib import Path
from urllib.request import ProxyHandler, build_opener
from zoneinfo import ZoneInfo

from inkling import ALIAS, DATA, NoRedirect, owned_listener
from path_native_client import _post


UPSTREAM = "19bc41dbb41e858eebc269b49ccdec1f0d28880c"
PORT = 18767
PROMPT = "what day is today"


def fingerprint(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def owner():
    expected = DATA / "build/llama.cpp-b12622-cuda/bin/llama-server"
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            if (proc / "exe").resolve(strict=True) == expected and owned_listener(int(proc.name), PORT):
                return proc, expected
        except (PermissionError, FileNotFoundError, ProcessLookupError):
            continue
    raise RuntimeError(f"The expected pristine control binary does not own loopback port {PORT}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5)
    a = parser.parse_args()
    if a.output.exists() or a.repeats < 1:
        parser.error("Use a new output filename and a positive number of repetitions.")
    proc, exe = owner()
    opener = build_opener(ProxyHandler({}), NoRedirect())
    url = f"http://127.0.0.1:{PORT}/v1/chat/completions"
    common = {"model": ALIAS, "temperature": 0, "seed": 42, "max_tokens": 256,
              "stream": False, "return_tokens": True, "verbose": True}
    report = {
        "started": dt.datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(), "base_commit": UPSTREAM,
        "binary": str(exe), "pid": int(proc.name), "sha256": fingerprint(exe), "url": url,
        "launch_argv": (proc / "cmdline").read_bytes().decode().strip("\0").split("\0"),
        "request_defaults": common, "prompt": PROMPT,
        "method": "Model resident; first send one unrelated warmup. For each cache profile, prime the exact prompt under its own request settings, then measure repeated calls. Profiles run off followed by on. Complete loopback HTTP timing uses perf_counter_ns. Report native cache counters as observed, including when the server does not honor the requested setting.",
        "percentiles": "Median and nearest-rank p95. At n=5 p95 is the maximum.", "runs": [], "profiles": {},
        "control_library_sha256": {lib.name: fingerprint(lib) for lib in
                                   sorted({p.resolve() for p in exe.parent.glob("*.so*") if p.is_file()})},
    }

    def request(label, cache, text):
        body = {**common, "messages": [{"role": "user", "content": text}], "cache_prompt": cache}
        data, elapsed = _post(opener, url, body)
        trace = data["__verbose"]
        run = {"label": label, "cache_prompt_requested": cache, "elapsed_ms": elapsed,
               "prompt": text, "rendered_prompt": trace["prompt"], "raw_ids": trace["tokens"],
               "answer": data["choices"][0]["message"]["content"], "finish_reason": trace["stop_type"],
               "usage": data.get("usage", {}), "timings": trace.get("timings", data.get("timings")),
               "tokens_evaluated_field": trace.get("tokens_evaluated"), "tokens_predicted": trace.get("tokens_predicted")}
        report["runs"].append(run)
        if "anpm" in data or "anpm" in trace:
            raise ValueError("Native ANPM fields appeared in the upstream control.")
        if not run["raw_ids"] or len(run["raw_ids"]) != run["tokens_predicted"]:
            raise ValueError("Incomplete upstream token trace.")
        return run

    def output_signature(run):
        return (run["raw_ids"], run["answer"], run["finish_reason"], run["rendered_prompt"])

    with a.output.open("x", encoding="utf-8") as result:
        try:
            request("unrelated_warmup", False, "What is 2 + 2? Reply with just the number.")
            reference = None
            for cache in (False, True):
                name = "cache_on" if cache else "cache_off"
                prime = request(name + "_prime", cache, PROMPT)
                if reference is None:
                    reference = output_signature(prime)
                samples = [request(f"{name}_{i+1}", cache, PROMPT) for i in range(a.repeats)]
                ms = sorted(x["elapsed_ms"] for x in samples)
                report["profiles"][name] = {
                    "n": len(ms), "median_ms": statistics.median(ms), "p95_ms": ms[math.ceil(len(ms)*.95)-1],
                    "all_outputs_match_reference": all(output_signature(x) == reference for x in [prime] + samples),
                    "cached_prompt_tokens": [r["usage"].get("prompt_tokens_details", {}).get("cached_tokens") for r in samples],
                    "prompt_positions_evaluated": [(r["timings"] or {}).get("prompt_n") for r in samples],
                }
            report["status"] = "complete"
        except Exception as exc:
            report["status"] = "failed"
            report["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            report["finished"] = dt.datetime.now(ZoneInfo("Asia/Tokyo")).isoformat()
            json.dump(report, result, indent=2, ensure_ascii=False)
            result.write("\n")
    print(json.dumps(report["profiles"], indent=2))


if __name__ == "__main__":
    main()
