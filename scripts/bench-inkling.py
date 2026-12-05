"""Capture llama-bench raw samples and Linux child resource usage for the WSL control."""

import argparse
import hashlib
import json
import os
import resource
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    data = Path.home() / ".local/share/anpm"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=data / "build/llama.cpp-b12622-cuda/bin/llama-bench")
    parser.add_argument("--model", type=Path, default=data / "models/Inkling-2-Mini-8GB-32K.gguf")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output filename to preserve previous samples")
    args.engine = args.engine.resolve()
    args.model = args.model.resolve()
    model_hash = sha256(args.model)
    expected = "b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699"
    if model_hash != expected:
        parser.error("Model digest differs from the baseline on record")
    command = [str(args.engine), "-m", str(args.model), "--offline", "-dev", "CUDA0", "-ngl", "99",
               "-p", "128", "-n", "32", "-r", "5", "-t", "4", "-b", "64", "-ub", "16",
               "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-o", "json"]
    started = time.monotonic()
    proc = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True, timeout=300)
    wall = time.monotonic() - started
    # This process has launched only the one native child.
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    rows = json.loads(proc.stdout)
    if len(rows) != 2 or {(r["n_prompt"], r["n_gen"]) for r in rows} != {(128, 0), (0, 32)}:
        raise ValueError("Unexpected native benchmark cases")
    if any(len(r["samples_ns"]) != 5 or "4070" not in r["gpu_info"] for r in rows):
        raise ValueError("Missing repetitions or expected GPU")
    if any(not "19bc41dbb41e858eebc269b49ccdec1f0d28880c".startswith(r["build_commit"])
           for r in rows):
        raise ValueError("Native benchmark does not report the pinned control revision")
    libraries = sorted({lib.resolve() for lib in args.engine.parent.glob("*.so*") if lib.is_file()})
    result = {
        "recorded_utc": datetime.now(timezone.utc).isoformat(),
        "kernel": os.uname().release,
        "command": command,
        "model_sha256": model_hash,
        "binary_sha256": sha256(args.engine),
        "build_library_sha256": {lib.name: sha256(lib) for lib in libraries},
        "native_process_wall_seconds": wall,
        "peak_native_process_rss_kib": usage.ru_maxrss,
        "native_cpu_user_seconds": usage.ru_utime,
        "native_cpu_system_seconds": usage.ru_stime,
        "results": rows,
    }
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")
    for r in rows:
        print(f"pp={r['n_prompt']} tg={r['n_gen']}  {r['avg_ts']:.2f} ± {r['stddev_ts']:.2f} tokens/s")


if __name__ == "__main__":
    main()
