"""Paired foreground measurements. The only per-arm change is scheduler participation."""
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import statistics
import tempfile
import time

from study import HERE, PREVIOUS, SEED, seed
from moc_auto_sleep import activity, configure, resume, status
from moc_client import ask_moc
from moc_ram import RamAdmissions

rng = random.Random(374020)
clock = "2026-12-12T00:00:00+00:00"

def sample(fn):
    start = time.perf_counter_ns()
    value = fn()
    return (time.perf_counter_ns() - start) / 1000, value

def summarize(raw):
    times = sorted(raw)
    return dict(n=len(raw), p50_us=statistics.median(times),p95_us=times[(len(times)*95+99)//100-1])

def order():
    arms = ["off", "on"]
    rng.shuffle(arms)
    return arms

def main():
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    os.environ.update(ANPM_SLEEP_GENERATIONS="auto", ANPM_NATIVE_URL="http://127.0.0.1:1",ANPM_AUTO_SLEEP="on")
    data = {k: {"off":[], "on":[]} for k in ("public_hit", "activity_only", "checkpoint_and_notify")}
    with tempfile.TemporaryDirectory(prefix="anpm-sleep-overhead-") as temp:
        folder = Path(temp) / "source"
        seed(folder)
        configure(folder, mode="automatic")   # No pending changes to this store.
        store = RamAdmissions(folder)
        records = store.records()
        prompts = [" || ".join(parts) for parts in json.loads((PREVIOUS/"workload.json").read_bytes())]
        def ask(prompt):
            return ask_moc(prompt, desktop_clock=clock, grounded=True, save=False, admissions_path=store)
        reference = [ask(prompt)["answer"] for prompt in prompts]
        for i in range(272):
            p = rng.randrange(len(prompts))
            for arm in order():
                os.environ["ANPM_AUTO_SLEEP"] = arm
                elapsed, run = sample(lambda: ask(prompts[p]))
                assert run["answer"] == reference[p] and run["route"] == "moc" and run["prompt_rows"] + run["decode_rows"] == 0
                if i >= 16:
                    data["public_hit"][arm].append(elapsed)
        assert status(folder)["completed_cycles"] == 0
        def empty():
            with activity(folder):
                pass
        for _ in range(256):
            for arm in order():
                os.environ["ANPM_AUTO_SLEEP"] = arm
                data["activity_only"][arm].append(sample(empty)[0])
        for repetition in range(6):
            stores = {arm:RamAdmissions(Path(temp) / f"batch-{repetition}-{arm}") for arm in order()}
            os.environ["ANPM_AUTO_SLEEP"] = "on"
            configure(stores["on"].path, mode="manual")
            rng.shuffle(records)
            for row in records:
                for arm in order():
                    os.environ["ANPM_AUTO_SLEEP"] = arm
                    dur, _ = sample(lambda: stores[arm].admit(row["contract"], row["program"], row["provenance"], graph=row.get("graph")))
                    data["checkpoint_and_notify"][arm].append(dur)
            os.environ["ANPM_AUTO_SLEEP"] = "on"
            assert status(stores["on"])["pending"] == len(records) and not status(stores["on"])["completed_cycles"]
    stats = {name:{arm:summarize(xs) for arm,xs in values.items()} for name,values in data.items()}
    out = dict(seed_sha256=sha256(SEED.read_bytes()).hexdigest(),cpu=cpu,seed=374020,units="microseconds",
               modes="off and on; automatic with empty queue for public hits, manual for durable checkpoint timing",
               teacher_positions=0, sleep_cycles=0, stats=stats, samples=data)
    (HERE/"overhead.json").write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps(stats,indent=2))

if __name__ == "__main__":
    main()
