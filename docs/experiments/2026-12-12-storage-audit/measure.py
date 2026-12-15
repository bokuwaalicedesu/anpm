"""Compare resident Python allocations and hot desktop percentage execution under two module roots."""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter_ns
import tracemalloc

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"
MODULES = ["moc_native_arena", "moc_dendrite_numeric", "moc_graph_codec", "moc_ram"]


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoints(store):
    files = sorted([*store.glob("*.apm"), *(store / "context-links").glob("*.acl"),
                    *(store / "context-links").glob("*.bin")])
    return {str(f.relative_to(store)): checksum(f) for f in files}


def worker(directory, store_path, samples):
    import moc_native_arena as native
    import moc_dendrite_numeric as numeric
    from moc_numeric_desktop import AMOUNT_EXAMPLE, evaluate, sections
    from moc_ram import RamAdmissions

    for name in MODULES:
        assert Path(sys.modules[name].__file__).resolve() == directory / (name + ".py")
    assert Path(sys.modules["moc_numeric_desktop"].__file__).resolve() == SCRIPTS / "moc_numeric_desktop.py"
    store = RamAdmissions(store_path)

    def ask():
        return evaluate(sections(AMOUNT_EXAMPLE), store, backend="native")

    def release():
        native._residents.pop(store, None)
        numeric._verified_plan.cache_clear()
        gc.collect()

    # Warm unrelated library and interpreter caches. Measure the objects the
    # two target caches actually release, independently of the latency samples.
    ask()
    release()
    tracemalloc.start(1)
    ask()
    gc.collect()
    loaded = tracemalloc.take_snapshot()
    release()
    unloaded = tracemalloc.take_snapshot()
    tracemalloc.stop()
    filters = [tracemalloc.Filter(False, __file__),
               tracemalloc.Filter(False, tracemalloc.__file__)]
    removed = loaded.filter_traces(filters).compare_to(unloaded.filter_traces(filters), "filename")
    retained = sum(row.size_diff for row in removed)

    for _ in range(20):
        reference = ask()
    assert reference["numeric_backend"] == "C++ arena" and reference["prepared_plan_hit"]
    assert reference["answer"].splitlines() == ["1. 20 litres", "2. 220 litres"]
    assert len(reference["numeric_transfers"]) == 1 and reference["numeric_transfers"][0]["value"] == "20"

    times = []
    for _ in range(samples):
        start = perf_counter_ns()
        answer = ask()
        elapsed = perf_counter_ns() - start
        assert answer == reference
        times.append(elapsed)
    return dict(retained_python_bytes=retained, native=native.resident_stats(store),
                ns=times, result=reference, verified_cache=numeric._verified_plan.cache_info()._asdict())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--store", type=Path, default=Path.home() / ".local/state/anpm/pathways")
    parser.add_argument("--cpu", type=int, default=6)
    parser.add_argument("--pairs", type=int, default=8)
    parser.add_argument("--samples", type=int, default=128)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker.resolve(), args.store, args.samples)))
        return
    if not (args.library and args.baseline and args.output):
        parser.error("--baseline, --library and --output are required")
    allowed = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {args.cpu})
    versions = {"before": args.baseline.resolve(), "after": SCRIPTS}
    def module_digests():
        return {arm: {name: checksum(directory / (name + ".py")) for name in MODULES}
                for arm, directory in versions.items()}

    sources = module_digests()
    desktop_digest = checksum(SCRIPTS / "moc_numeric_desktop.py")
    digest = checkpoints(args.store)
    records, reference = [], None
    for pair in range(args.pairs):
        for arm in (list(versions) if pair % 2 == 0 else list(reversed(versions))):
            directory = versions[arm]
            env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (directory, SCRIPTS))),
                       ANPM_ARENA_LIBRARY=str(args.library.resolve()), PYTHONDONTWRITEBYTECODE="1",
                       PYTHONHASHSEED="0")
            cmd = [sys.executable, __file__, "--worker", str(directory), "--store", str(args.store),
                   "--samples", str(args.samples)]
            row = json.loads(subprocess.check_output(cmd, env=env, cwd=ROOT, text=True))
            actual = row.pop("result")
            if reference is None:
                reference = actual
            assert actual == reference, "Different result, stage or dendrite trace"
            records.append(dict(pair=pair + 1, arm=arm, **row))

    assert digest and checkpoints(args.store) == digest, "Store changed during measurement"
    assert sources == module_digests() and desktop_digest == checksum(SCRIPTS / "moc_numeric_desktop.py")
    result = dict(cpu=args.cpu, original_affinity=allowed, cpu_model=next(
        line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
        if line.startswith("model name")), python=sys.version, system=platform.platform(),
        native_library_sha256=checksum(args.library), samples_per_process=args.samples,
        module_sha256=sources, desktop_sha256=desktop_digest,
        store=str(args.store), checkpoints_before_and_after=digest, result=reference, blocks=records)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    for arm in versions:
        rows = [row for row in records if row["arm"] == arm]
        print(arm, "retained bytes", [row["retained_python_bytes"] for row in rows],
              "median of block medians in us", median(median(r["ns"]) for r in rows) / 1000,
              "native", rows[0]["native"])


if __name__ == "__main__":
    main()
