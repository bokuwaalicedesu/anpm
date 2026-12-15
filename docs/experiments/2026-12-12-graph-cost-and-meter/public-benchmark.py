"""Paired warm public ask_moc timings on two privately leased direct layouts."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
import random
from statistics import median
import subprocess
import sys
import tarfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIOR = HERE.parent / "2026-12-12-direct-consolidation"
sys.path.insert(0, str(ROOT / "scripts"))
LAYOUTS = {"flat": "local", "link": "percentage_amount+rate_fraction"}
SIZE = {"flat": 766, "link": 756}
PROMPTS = [" || ".join(q) for q in json.loads((PRIOR / "workload.json").read_bytes())]
EXPECTED = ((20, 220), (72, 72), (180, 30), (30, 150))
SEED = PRIOR / "serving-seed.tar.gz"
SEED_SHA = "9fb35de4c16ab8fdbe3232ac0cf82799265d37d9d34efc0d223f6dad5b4985fd"
CLOCK = "2026-12-12T00:00:00+00:00"
ROUNDS = 64
WORKERS = 12

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def pct95(values):
    return sorted(values)[math.ceil(len(values)*0.95)-1]

def prepare(temp):
    from moc_sleep import discover, load_roots, pack
    from moc_sleep_generation import head, stage_benchmark, source_identity
    from moc_auto_sleep import resume
    assert digest(SEED) == SEED_SHA
    report = json.loads((PRIOR / "results.json").read_bytes())
    rows = {r["id"]: r for r in report["candidates"]}
    result = {}
    for arm, name in LAYOUTS.items():
        store = temp / arm
        store.mkdir()
        with tarfile.open(SEED, "r:gz") as archive:
            archive.extractall(store, filter="data")
        roots = load_roots(store)
        priority = json.loads((PRIOR / "scan.json").read_text())["scan_order"]
        groups = discover(roots, priority={k:i for i,k in enumerate(priority)})
        selected = rows["direct:" + name]
        image, _ = pack(roots, groups, selected["helpers"], False)
        checksum = sha256(image).hexdigest()
        source = source_identity(store)
        assert len(roots) == 15 and len(image) == SIZE[arm]
        if arm == "link":
            assert checksum == digest(PRIOR / "selected-arena.bin")
        # This fixture enables the private mechanism in both arms without installing
        # a release. The numbers are the recorded earlier unleased preflight values.
        permissions = dict(fixture="private paired-layout comparison", source=source, arena_sha256=checksum,
                           heldout_cases=selected["logical_roots_checked"], heldout_passed=selected["logical_roots_checked"],
                           regressions=0,baseline_resident_bytes=rows["growing"]["accounted_resident_bytes"],
                           candidate_resident_bytes=selected["accounted_resident_bytes"],
                           candidate_p95_us=selected["public_p95_us"], limit_p95_us=selected["limit_us"],
                           release_checkpointed=False)
        generation = stage_benchmark(store, image, source=source, expected_head=head(store), qualification=permissions)
        resume(store)
        result[arm] = dict(source=source, arena_sha256=checksum, image_bytes=len(image), generation=generation)
    assert result["flat"]["source"] == result["link"]["source"]
    return result

def worker(temp, trial, cpu):
    os.sched_setaffinity(0,{cpu})
    from moc_auto_sleep import status
    from moc_client import ask_moc
    from moc_ram import RamAdmissions
    from moc_sleep_generation import serving_store
    randomizer = random.Random(20261212 + trial)
    stores = {arm: RamAdmissions(temp / arm) for arm in LAYOUTS}
    def one(arm, case):
        t = perf_counter_ns()
        run = ask_moc(PROMPTS[case], admissions_path=stores[arm], desktop_clock=CLOCK, grounded=True, save=False)
        elapsed = perf_counter_ns()-t
        trace = run["context_trace"]
        assert run["route"] == "moc" and run["prompt_rows"] == run["decode_rows"] == 0
        assert run["foreground_teacher_calls"] == [] and trace["numeric_backend"] == "C++ direct shared helpers"
        assert tuple(Decimal(s.split()[0]) for s in trace["answers"]) == EXPECTED[case]
        signature = {key:trace[key] for key in ("answers", "numeric_transfers", "visits", "schedule")}
        return elapsed, (run["answer"],signature)
    answers, samples = {}, []
    for warm in range(8):
        for case in range(4):
            order = list(LAYOUTS)
            if (trial+warm+case)%2:
                order.reverse()
            result = [one(arm,case)[1] for arm in order]
            assert result[0] == result[1]
            answers[case] = result[0][0]
    starts = [randomizer.randrange(2) for _ in PROMPTS]
    for block in range(ROUNDS):
        cases = list(range(4))
        randomizer.shuffle(cases)
        for case in cases:
            a,b = ("flat","link") if (block+starts[case])%2 else ("link","flat")
            x, first = one(a,case)
            y, second = one(b,case)
            assert first == second
            samples.append(dict(case=case,first=a,block=block,**{a:x,b:y}))
    allocation = {}
    for arm,store in stores.items():
        st=status(store.path)
        assert st["pending"] == st["completed_cycles"] == 0 and st["enabled"] and not st["last_error"]
        with serving_store(store) as active:
            allocation[arm]=active.image.stats()
            assert allocation[arm]["requested_bytes"] == SIZE[arm]
    return dict(trial=trial,answers=answers,image_allocations=allocation,
                summary={arm:{"p50_us":median(row[arm] for row in samples)/1000,
                              "p95_us":pct95([row[arm] for row in samples])/1000}
                         for arm in LAYOUTS},samples_ns=samples)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker",type=int)
    parser.add_argument("--stores",type=Path)
    parser.add_argument("--cpu",type=int,default=8)
    parser.add_argument("--output",type=Path,default=HERE/"public-results.json")
    args=parser.parse_args()
    os.environ.update(ANPM_NATIVE_URL="http://127.0.0.1:1",ANPM_SLEEP_GENERATIONS="on",ANPM_AUTO_SLEEP="on")
    if args.worker is not None:
        print(json.dumps(worker(args.stores,args.worker,args.cpu)))
        return
    if args.cpu not in os.sched_getaffinity(0):
        parser.error("Choose a CPU from this process's affinity mask")
    from moc_sleep_generation import benchmark_workspace
    with benchmark_workspace(prefix="anpm-paired-public-") as directory:
        temp=Path(directory)
        images=prepare(temp)
        trials=[]
        for i in range(WORKERS):
            record=subprocess.check_output([sys.executable,__file__,"--worker",str(i),"--stores",str(temp),
                                            "--cpu",str(args.cpu)],env={**os.environ,"PYTHONHASHSEED":"37"},text=True)
            trials.append(json.loads(record))
    output=dict(source_archive_sha256=SEED_SHA,images=images,python=sys.version,kernel=platform.release(),
                cpu=args.cpu,cpu_siblings=Path(f"/sys/devices/system/cpu/cpu{args.cpu}/topology/thread_siblings_list").read_text().strip(),
                prompts=PROMPTS,expected=EXPECTED,rounds=ROUNDS,workers=WORKERS,teacher_positions=0,
                compared_requests_per_arm=ROUNDS*len(PROMPTS)*WORKERS,
                summary={},trials=trials)
    for metric in ("p50_us","p95_us"):
        rows=[t["summary"] for t in trials]
        deltas=[row["link"][metric]-row["flat"][metric] for row in rows]
        output["summary"][metric]={arm:median(row[arm][metric] for row in rows) for arm in LAYOUTS}
        output["summary"][metric].update(paired_delta_median=median(deltas),paired_delta_min=min(deltas),
                                         paired_delta_max=max(deltas),shared_faster_trials=sum(v<0 for v in deltas))
    args.output.write_text(json.dumps(output,separators=(",",":"))+"\n")
    print(json.dumps(output["summary"],indent=2))

if __name__ == "__main__":
    main()
