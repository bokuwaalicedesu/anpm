"""Reproduce paired scores and resource costs for the two shipped task observers."""
import argparse
from datetime import datetime, timezone
import gc
import hashlib
import json
from pathlib import Path
import platform
import random
import statistics
import tempfile
import time
import tracemalloc

from moc_task_router import MODEL_PATH, TaskRouter, load_router

ROOT = Path(__file__).resolve().parents[1]
BANKS = ROOT / "benchmarks"
BASELINE = BANKS / "moc-task-heads-mixed-v1.json"
BASELINE_SHA = "0f8e1c6c4d0213c74baaeed1f531affcafe2ef947d9eb8fac9928fb90670ea26"
TARGET_IDS = {"fresh-01", "fresh-05", "fresh-06", "fresh-09", "fresh-11", "fresh-13"}


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def compare(row, cohort, models):
    observations = {name: model.describe(row["prompt"]) for name, model in models.items()}
    return {"id": row["id"], "group": cohort, "family": row["family"], "prompt": row["prompt"],
            "expected": row["labels"], "target": row["id"] in TARGET_IDS,
            "predicted": {k: v["facets"] for k, v in observations.items()},
            "exact": {k: set(v["facets"]) == set(row["labels"]) for k, v in observations.items()},
            "scores": observations["candidate"]["scores"], "spans": observations["candidate"]["spans"]}


def score(rows):
    return {"n": len(rows), **{name: sum(r["exact"][name] for r in rows) for name in ("baseline", "candidate")},
            "recovered": [r["id"] for r in rows if r["exact"]["candidate"] and not r["exact"]["baseline"]],
            "regressed": [r["id"] for r in rows if r["exact"]["baseline"] and not r["exact"]["candidate"]]}


def resource_costs(models, rows, rounds):
    # Warm all paths, then alternate which observer goes first within each pair.
    for model in models.values():
        for row in rows:
            model.describe(row["prompt"])
    times = {name: [] for name in models}
    ordered = list(models.items())
    samples = list(rows)
    rng = random.Random(71026)
    for turn in range(rounds):
        rng.shuffle(samples)
        for idx, row in enumerate(samples):
            for name, model in (ordered if (turn + idx) % 2 == 0 else reversed(ordered)):
                start = time.perf_counter_ns()
                model.describe(row["prompt"])
                times[name].append((time.perf_counter_ns() - start) / 1000)

    costs = {}
    for name, model in ordered:
        data = (BASELINE if name == "baseline" else MODEL_PATH).read_bytes()
        gc.collect()
        tracemalloc.start()
        try:
            replica = type(model)(data)
            retained, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert replica.digest == model.digest
        del replica
        values = times[name]
        costs[name] = {"calls": len(values), "warm_median_us": statistics.median(values),
                       "warm_p95_us": statistics.quantiles(values, n=100, method="inclusive")[94],
                       "serialized_bytes": len(data), "python_retained_bytes": retained,
                       "python_peak_load_bytes": peak, "model_sha256": model.digest}
    return costs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Directory for new reports")
    parser.add_argument("--rounds", type=int, default=40)
    parser.add_argument("--live", action="store_true", help="Also run the desktop request path through local Inkling")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    old = TaskRouter(BASELINE.read_bytes())
    if old.digest != BASELINE_SHA:
        raise ValueError("Unexpected historical mixed v1 model")
    models = {"baseline": old, "candidate": load_router()}
    original = read(BANKS / "moc-task-facets-v1.json")["test"]
    followup = read(BANKS / "moc-task-compounds-v1.json")["fresh"]
    assert {r["id"] for r in followup if len(r["labels"]) > 1} == TARGET_IDS
    rows = [compare(row, group, models) for group, corpus in (("original", original), ("followup", followup))
            for row in corpus]
    summary = {k: score([r for r in rows if r["group"] == k]) for k in ("original", "followup")}
    summary["targets"] = score([r for r in rows if r["target"]])
    assert [summary[k]["baseline"] for k in ("original", "followup", "targets")] == [13, 7, 0]
    cpuinfo = Path("/proc/cpuinfo").read_text().splitlines()
    report = {
        "schema": "anpm.task-router-paired.v1", "utc": datetime.now(timezone.utc).isoformat(),
        "summary": summary, "cases": rows,
        "resources": resource_costs(models, rows, args.rounds),
        "resource_method": {"rounds": args.rounds, "seed": 71026, "prompts": len(rows),
                            "order": "Shuffled each round. First observer alternates within pairs. One full warmup.",
                            "latency": "Wall time for Python describe(prompt) including construction of its evidence result.",
                            "memory": "Incremental tracemalloc allocations at construction from preloaded bytes. "
                                      "Excludes input bytes, imports, allocator overhead, native memory and Inkling."},
        "environment": {"python": platform.python_version(), "kernel": platform.release(),
                        "cpu": next(s.split(":", 1)[1].strip() for s in cpuinfo if s.startswith("model name"))},
        "source_sha256": {name: hashlib.sha256((BANKS / name).read_bytes()).hexdigest()
                          for name in ("moc-task-facets-v1.json", "moc-task-compounds-v1.json")},
    }
    save(args.output / "development.json", report)
    print(json.dumps({"summary": summary, "resources": report["resources"]}, indent=2))
    if args.live:
        from moc_client import ask_moc
        case = next(r for r in rows if r["id"] == "fresh-06")
        with tempfile.TemporaryDirectory() as directory:
            run = ask_moc(case["prompt"], save=False, admissions_path=Path(directory) / "admissions.sqlite3")
        save(args.output / "live.json", run)
        assert run["route"] == "inkling" and run["native"]["finish_reason"] == "eos"
        assert run["task_facets"]["model_sha256"] == models["candidate"].digest
        assert set(run["task_facets"]["facets"]) == set(case["expected"])
        print(json.dumps({k: run[k] for k in ("route", "answer", "elapsed_ms", "prompt_rows", "decode_rows")}))


if __name__ == "__main__":
    main()
