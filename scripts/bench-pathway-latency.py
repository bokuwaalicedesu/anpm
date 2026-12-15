"""Attribute serving time on nine verified percentage graph hits from the paired trial."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import re
from statistics import mean, median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import moc_client as client
from moc_ram import Packed, RamAdmissions

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/experiments/2026-12-07-ram-pathways"
SIX = ROOT / "docs/experiments/2026-12-07-skill-pairs/paired.json"
SEED = 1743


def load(path):
    return json.loads(path.read_bytes())


def distribution(values):
    ordered = sorted(values)
    return {"n": len(values), "mean_us": mean(values), "median_us": median(values),
            "p95_us": ordered[math.ceil(.95*len(values))-1]}


def elapsed(start):
    return (perf_counter_ns() - start) / 1000


def save_record(store, row):
    return store.admit(row["contract"], row["program"], row["provenance"], graph=row["graph"])


def recovered(folder, rows):
    writer = RamAdmissions(folder)
    for row in rows:
        save_record(writer, row)
    store = RamAdmissions(folder)
    assert store.records() == writer.records()
    return store


def call(store, case, clock, history):
    start = perf_counter_ns()
    run = client.ask_moc(case["prompt"], desktop_clock=clock, admissions_path=store, save=history)
    wall = elapsed(start)
    if (run["route"] != "moc" or run["answer"] != case["hybrid"]["answer"] or run["prompt_rows"]
            or run["decode_rows"] or run["admission"]["decision"] != "hit"):
        raise RuntimeError("Hit parity failed: " + case["id"])
    return wall, run


def archived(runtime):
    if runtime["status"] != "complete":
        raise ValueError("Expected a completed trial")
    cases = runtime["cases"]
    hits = [r["hybrid"] for r in cases if r["hybrid"]["route"] == "moc"]
    fallbacks = [r["hybrid"] for r in cases if r["hybrid"]["route"] == "inkling"]
    assert len(hits) + len(fallbacks) == len(cases)
    timings = [next(s for s in x["stages"] if s["name"]=="native" and s["status"]=="executed")
               ["details"]["llama_cpp_timings"] for x in fallbacks]
    originals = load(SIX)["cases"]
    primer = [p["sample"] for p in runtime["primers"]]
    return {"cases":len(cases), "hits":len(hits), "fallbacks":len(fallbacks),
            "direct_ms":sum(x["direct"]["elapsed_ms"] for x in cases),
            "hit_total_ms":sum(x["elapsed_ms"] for x in hits),
            "hit_median_ms":median(x["elapsed_ms"] for x in hits),
            "fallback_total_ms":sum(x["elapsed_ms"] for x in fallbacks),
            "fallback_prefill_ms":sum(x["prompt_ms"] for x in timings),
            "fallback_generation_ms":sum(x["predicted_ms"] for x in timings),
            "fallback_positions":sum(x["positions"] for x in fallbacks),
            "primer_total_ms":sum(x["elapsed_ms"] for x in primer),
            "primer_admission_gap_ms":[x["stages"][-1]["elapsed_us"]/1000 for x in primer],
            "six_compounds":[{"id":c["id"],"name":c["name"],"route":c["candidate"]["route"],
                              "ms":c["candidate"]["elapsed_ms"],"decision":c["candidate"]["trace"]["admission"]["decision"]}
                             for c in originals]}


def timed_hits(store, cases, clock, rounds):
    rng = random.Random(SEED)
    events = []
    for case in cases:
        call(store, case, clock, False)
        call(store, case, clock, True)
    for cycle in range(rounds):
        shuffled = rng.sample(cases, len(cases))
        for index, case in enumerate(shuffled):
            first = (cycle + index) % 2 == 0
            for history in (first, not first):
                wall, run = call(store, case, clock, history)
                events.append({"cycle":cycle, "id":case["id"], "history":history, "wall_us":wall,
                               "internal_us":run["elapsed_ms"]*1000})
    return events


def timed_stages(store, cases, clock, rounds):
    """Use exclusive buckets per request. Record nested materialization inside lookup separately."""
    totals = defaultdict(list)
    current = {}

    def wrapped(fn, key):
        def measure(*args, **kwargs):
            start = perf_counter_ns()
            result = fn(*args, **kwargs)
            current[key] = elapsed(start)
            return result
        return measure

    rng = random.Random(SEED)
    samples = []
    with ExitStack() as patches:
        for obj, name, key in ((client,"describe_task","task_observer"),
                               (client.temperature,"bind","temperature_match"),
                               (client.percentage,"bind","percentage_bind"), (store,"lookup","lookup"),
                               (Packed,"public","unpack"), (client.teacher_graph,"execute","execute")):
            patches.enter_context(patch.object(obj, name, wrapped(getattr(obj,name), key)))
        for _ in range(rounds):
            for case in rng.sample(cases,len(cases)):
                current.clear()
                wall, _ = call(store, case, clock, False)
                expected = {"task_observer","temperature_match","percentage_bind","lookup","unpack","execute"}
                if set(current) != expected:
                    raise RuntimeError("Expected all profiled functions")
                buckets = {k:v for k,v in current.items() if k != "lookup"}
                buckets["lookup_excluding_unpack"] = current["lookup"] - buckets["unpack"]
                buckets["other"] = wall - sum(buckets.values())
                if min(buckets.values()) < 0:
                    raise ValueError("Invalid interval partition")
                for k,v in buckets.items():
                    totals[k].append(v)
                totals["whole"].append(wall)
                samples.append({"id":case["id"], "wall_us":wall, **buckets})
    return {k:distribution(v) for k,v in totals.items()}, samples


def isolated_components(folder, rows, primers, cases, rounds):
    """Restoring uses validated captured records; sample new commits from the three genuine equations."""
    result = defaultdict(list)
    for i in range(rounds):
        start = perf_counter_ns()
        store = RamAdmissions(folder / "paths")
        result["reopen_three_records"].append(elapsed(start))
        os_store = RamAdmissions(folder / ("admission-" + str(i)))
        for p in primers:
            sample = p["sample"]
            recipe = sample["admission"]
            teacher = {"route":"inkling", "id":recipe["teacher_request_id"], "finish_reason":"eos",
                       "prompt_rows":sample["prompt_rows"], "answer":sample["answer"]}
            start = perf_counter_ns()
            graph, evidence = client.teacher_graph.compile_teacher(teacher, sample["bindings"])
            result["compile_and_prove"].append(elapsed(start))
            assert graph == sample["compiled_graph"]
            program = [n["op"] for n in graph["nodes"]]
            start = perf_counter_ns()
            os_store.admit(recipe["contract"], program, evidence, graph=graph)
            result["admit_always"].append(elapsed(start))
        for c in cases:
            trace = c["hybrid"]
            start = perf_counter_ns()
            answer, _ = client.teacher_graph.execute(trace["compiled_graph"], trace["bindings"])
            result["execute_without_node_events"].append(elapsed(start))
            assert answer == trace["answer"]
        assert len(store.records()) == len(rows)
    return {k:distribution(v) for k,v in result.items()}, result


def audit_worker(folder):
    runtime = load(ARCHIVE/"runtime.json")
    rows = load(ARCHIVE/"learned-graph.json")["rows"]
    case = next(c for c in runtime["cases"] if c["hybrid"]["route"]=="moc")
    store = recovered(folder/"paths", rows)
    os.environ["ANPM_MOC_HISTORY"] = str(folder/"history.jsonl")
    call(store, case, runtime["clock"], False)
    for label in ("hit_no_history", "hit_with_history", "new_admission"):
        os.write(2, f"ANPM_MEASURE_BEGIN {label}\n".encode())
        if label == "new_admission":
            save_record(RamAdmissions(folder/"new"), rows[0])
        else:
            call(store, case, runtime["clock"], label=="hit_with_history")
        os.write(2,b"ANPM_MEASURE_END\n")


def syscall_counts(folder):
    log = folder/"strace.log"
    watched = "fsync,fdatasync,rename,renameat,renameat2,openat,flock,write"
    command = ["strace", "-yy", "-s", "200", "-o", str(log), "-e", "trace="+watched,
               sys.executable, __file__, "--audit-worker", str(folder)]
    subprocess.run(command, check=True, capture_output=True)
    label = None
    traced = {}
    for line in log.read_text().splitlines():
        if label is None:
            m = re.search(r"ANPM_MEASURE_BEGIN (\w+)", line)
            if m:
                label = m.group(1)
                traced[label] = []
        elif "ANPM_MEASURE_END" in line:
            label = None
        else:
            traced[label].append(line.replace(str(folder),"<scratch>"))
    if set(traced) != {"hit_no_history","hit_with_history","new_admission"}:
        raise RuntimeError("Missing syscall audit sections")
    result = {}
    for label, lines in traced.items():
        counts = Counter(line.partition("(")[0] for line in lines)
        syncs = [s for s in lines if s.startswith(("fsync(","fdatasync("))]
        result[label] = {"calls":dict(counts), "syncs":syncs,
                         "files":[s for s in lines if s.startswith(("openat(","rename"))]}
    if result["hit_no_history"]["calls"] or len(result["hit_with_history"]["syncs"]) != 1:
        raise RuntimeError("Unexpected filesystem activity while serving")
    if "history.jsonl" not in result["hit_with_history"]["syncs"][0] or not result["new_admission"]["syncs"]:
        raise RuntimeError("Unexpected durability boundary")
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path)
    ap.add_argument("--rounds",type=int,default=40)
    ap.add_argument("--audit-worker",type=Path,help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.audit_worker:
        audit_worker(args.audit_worker)
        return
    if not args.output or args.rounds < 2:
        ap.error("Supply --output DIRECTORY and at least two rounds")
    runtime = load(ARCHIVE/"runtime.json")
    rows = load(ARCHIVE/"learned-graph.json")["rows"]
    cases = [c for c in runtime["cases"] if c["hybrid"]["route"]=="moc" and c["route_check"]]
    if len(cases) != 9 or len(rows) != 3:
        raise ValueError("Expected the original nine hits and three admitted records")
    with TemporaryDirectory(prefix="anpm-latency-") as scratch:
        folder = Path(scratch)
        os.environ["ANPM_MOC_HISTORY"] = str(folder/"history.jsonl")
        store = recovered(folder/"paths", rows)
        with patch.object(client, "native_control", side_effect=AssertionError("Unplanned model call")):
            hits = timed_hits(store,cases,runtime["clock"],args.rounds)
            stages, stage_samples = timed_stages(store,cases,runtime["clock"],args.rounds)
        components, component_samples = isolated_components(folder,rows,runtime["primers"],cases, min(20,args.rounds))
        (folder/"audit").mkdir()
        syscall = syscall_counts(folder/"audit")
        filesystem = subprocess.check_output(["findmnt","-n","-o","FSTYPE,TARGET","-T",scratch],text=True).strip()
    output = {"schema":"anpm.latency-profile.v1","recorded_utc":datetime.now(timezone.utc).isoformat(),
              "rounds":args.rounds,"case_ids":[c["id"] for c in cases],"seed":SEED,"filesystem":filesystem,
              "kernel":platform.release(),"python":platform.python_version(),
              "archived":archived(runtime),"stages":stages,"components":components,"syscall_audit":syscall,
              "samples":{"hits":hits,"stages":stage_samples,"components":component_samples}}
    for save, label in ((False,"history_off"),(True,"history_on")):
        output[label] = distribution([r["wall_us"] for r in hits if r["history"]==save])
    files = [Path(__file__), ARCHIVE/"runtime.json", ARCHIVE/"learned-graph.json", SIX]
    files += [ROOT/"scripts"/f for f in ("moc_client.py","moc_ram.py","moc_admission.py","moc_teacher_graph.py",
                                        "moc_task_router.py","moc_percentage.py","moc_temperature.py")]
    output["sha256"] = {str(p.resolve().relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    args.output.mkdir(parents=True,exist_ok=True)
    with (args.output/"profile.json").open("x") as f:
        json.dump(output, f, indent=2)
        f.write("\n")
    print(json.dumps({k:v for k,v in output.items() if k not in ("samples","sha256")}))


if __name__ == "__main__":
    main()
