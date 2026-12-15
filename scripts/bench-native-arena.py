"""Measure verified Python and prepared C++ pathways on the frozen discovery workload."""
from argparse import ArgumentParser
from fractions import Fraction
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
from runpy import run_path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import get_clock_info, perf_counter_ns

from moc_context_links import contract_id, inventory, publish_active
from moc_curriculum import write_durable
from moc_dendrite_numeric import NumericalRequest, discover_numeric

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-native-arena"
REFERENCE = run_path(str(ROOT / "scripts/bench-dendrite-order.py"))
SOURCE = REFERENCE["EVAL"]
ARMS = ("python_independent", "python_linked", "native_independent", "native_linked")
BALANCED = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
PROTOCOL = "c56f00ea1a45dd79333ab1332df1709419704c9465790e5791ab4881d083c988"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def distribution(samples):
    ordered = sorted(samples)
    return dict(n=len(ordered), median_ns=median(ordered), p95_ns=ordered[math.ceil(.95*len(ordered))-1],
                min_ns=ordered[0], max_ns=ordered[-1], samples_ns=samples)


def oracle(name, base, rate):
    base, rate = Fraction(base), Fraction(rate)
    delta = base * rate / 100
    if name == "amount_lost":
        return delta
    if name == "discount":
        return base - delta
    if name == "increased_final":
        return base + delta
    raise ValueError("No independent oracle for " + name)


def inputs(workload, records):
    return [(dict(base=base, rate=rate, parameter=rate, unit=unit),
             records[name]["contract"], records[name]["graph"]) for name,base,rate,unit in workload]


def verify(calls, workload, records, scenario, linked):
    if len(calls) != len(workload):
        raise ValueError("Lost a numerical result")
    transfer_expected = scenario == "producer_first" and linked
    rows = []
    for (name,base,rate,unit), call in zip(workload, calls, strict=True):
        result = Fraction(call["value"])
        if result != oracle(name,base,rate):
            raise ValueError(f"Wrong answer in {scenario}/{name}: {result}")
        uses_delta = transfer_expected and name in ("discount", "amount_lost")
        edges = call["reused"]
        if len(edges) != int(uses_delta):
            raise ValueError(f"Unexpected transfer count in {scenario}/{name}: {len(edges)}")
        ops = sum(n["op"] in ("add","subtract","multiply","divide") for n in records[name]["graph"]["nodes"])
        expected_operations = ops - 2 * uses_delta
        if call["operations"] != expected_operations:
            raise ValueError(f"Wrong dynamic arithmetic counter in {scenario}/{name}: {call['operations']}")
        for e in edges:
            donor = contract_id(records["increased_final"]["contract"])
            target = contract_id(records[name]["contract"])
            if ((e["parent"],e["target"],e["source_node"],e["target_node"]) != (donor,target,4,4)
                    or Fraction(e["value"]) != Fraction(base)*Fraction(rate)/100 or e["unit"] != "USD"):
                raise ValueError(f"Wrong transferred value, unit or endpoint: {e}")
        rows.append(dict(operation=name,base=base,rate=rate,unit=unit,answer=str(result),
                         operations=call["operations"],transfers=edges,
                         visited={str(i):str(Fraction(v)) for i,v in call["node_values"].items()}))
    return rows


def python_run(store, parts):
    request = NumericalRequest(store)
    return [request.evaluate(c,b) for b,c,_ in parts]


def profile(operations, check, repeats):
    """Warm each arm, then balance first-to-last placement and carryover over four periods."""
    samples = [[] for _ in ARMS]
    observations = {}
    for trial in range(-24,repeats):
        for index in BALANCED[trial % 4]:
            start = perf_counter_ns()
            result = operations[index]()
            elapsed = perf_counter_ns() - start
            row = check(index, result)
            if index in observations and observations[index] != row:
                raise ValueError("Different trace on a repeated request")
            observations[index] = row
            if trial >= 0:
                samples[index].append(elapsed)
    return {arm:dict(**distribution(samples[i]),calls=observations[i]) for i,arm in enumerate(ARMS)}


def native_loop(plans, bindings, blocks=25, inner=1024):
    bound = [plan.bind(bindings) for plan in plans]
    samples = [[],[]]
    for block in range(-2,blocks):
        for i in ([0,1] if block%2 == 0 else [1,0]):
            elapsed = bound[i].clock_runs(inner)
            if elapsed <= 0:
                raise ValueError("Invalid native loop duration")
            if block >= 0:
                samples[i].append(elapsed/inner)
    return {arm:dict(**distribution(times),requests_per_block=inner)
            for arm,times in zip(("independent","linked"),samples,strict=True)}


def desktop_check(store, repeats):
    from moc_numeric_desktop import AMOUNT_EXAMPLE, evaluate, sections
    questions = sections(AMOUNT_EXAMPLE)
    times = {"python":[], "native":[]}
    snapshots = {}
    for trial in range(-12,repeats):
        for backend in (("python","native") if trial%2==0 else ("native","python")):
            start = perf_counter_ns()
            data = evaluate(questions,store,backend=backend)
            elapsed = perf_counter_ns()-start
            expected_backend = "C++ arena" if backend=="native" else "Python reference"
            if data["numeric_backend"] != expected_backend or (backend=="native" and trial>=0 and not data["prepared_plan_hit"]):
                raise ValueError("Desktop did not exercise the requested warm backend")
            snapshot = dict(answer=data["answer"],schedule=data["schedule"],
                            operations=sum(v["operations"] for v in data["visits"]),
                            transfers=data["numeric_transfers"])
            if trial >= 0:
                times[backend].append(elapsed)
            if backend in snapshots and snapshots[backend] != snapshot:
                raise ValueError("Desktop route is nondeterministic")
            snapshots[backend] = snapshot
    if (snapshots["python"] != snapshots["native"] or not snapshots["native"]["transfers"]
            or "20 litres" not in snapshots["native"]["answer"] or "220 litres" not in snapshots["native"]["answer"]):
        raise ValueError("Normal desktop entry changed the expected results")
    original = inventory(store.path)[0]
    publish_active(store.path,[])
    without = evaluate(questions,store,backend="native")
    if without["numeric_transfers"] or without["answer"] != snapshots["native"]["answer"]:
        raise ValueError("Warmed desktop used a revoked link")
    discover_numeric(store)
    restored = evaluate(questions,store,backend="native")
    if restored["numeric_transfers"] != snapshots["native"]["transfers"] or set(original)!=set(inventory(store.path)[0]):
        raise ValueError("Could not restore certified transfer after discovery")
    return dict(prompt=AMOUNT_EXAMPLE,results=snapshots,times={b:distribution(t) for b,t in times.items()},
                revocation=dict(transfers_while_revoked=without["numeric_transfers"],restored=restored["numeric_transfers"],
                    backend_while_revoked=without["numeric_backend"], backend_after_restoration=restored["numeric_backend"]))


def run(out, repeats, cpu):
    from moc_native_arena import NativeArena, library_path
    initial_affinity = sorted(os.sched_getaffinity(0))
    if cpu is None:
        cpu = initial_affinity[0]
    if cpu not in initial_affinity:
        raise ValueError("Selected CPU is outside the allowed affinity mask")
    os.sched_setaffinity(0,{cpu})
    _, all_records = SOURCE["load_sources"]()
    records = {name:all_records[name] for name in ("increased_final","discount","amount_lost")}
    report = dict(schema="anpm.native-arena-bench.v1", original_affinity=initial_affinity,cpu=cpu,
                  uname=platform.uname()._asdict(),python=sys.version,
                  clock=get_clock_info("perf_counter").implementation,load_before=os.getloadavg(),
                  cpu_model=next(l.partition(":")[2].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                                 if l.startswith("model name")),
                  compiler=subprocess.check_output(["g++-13","--version"],text=True).splitlines()[0],
                  fixture_sha256=SOURCE["SEAL"],protocol_sha256=PROTOCOL,repeats=repeats,
                  source_hashes={str(p.relative_to(ROOT)):digest(p) for p in
                    [Path(__file__).resolve(),ROOT/"scripts/moc_native_arena.py",ROOT/"scripts/moc_dendrite_numeric.py",
                     ROOT/"scripts/moc_numeric_desktop.py",ROOT/"include/anpm/arena.h"]},
                  records={name:{"contract_id":contract_id(r["contract"]),"teacher_id":r["provenance"]["teacher_request_id"],
                                  "graph":r["graph"]} for name,r in records.items()},scenarios={})
    if digest(STUDY/"protocol.md")!=PROTOCOL:
        raise ValueError("Benchmark protocol changed")
    binary = library_path().resolve()
    cache = binary.parent/"CMakeCache.txt"
    report["build"] = {"library":str(binary),"sha256":digest(binary),
                       "cmake":[line for line in cache.read_text().splitlines()
                                if line.startswith(("CMAKE_BUILD_TYPE:","CMAKE_CXX_COMPILER:","CMAKE_CXX_FLAGS_RELEASE:","ANPM_SANITIZE:"))]}
    if "CMAKE_BUILD_TYPE:STRING=Release" not in report["build"]["cmake"]:
        raise ValueError("Benchmark requires release build")
    with TemporaryDirectory() as tmp:
        independent=SOURCE["seed"](Path(tmp)/"independent",records)
        linked=SOURCE["seed"](Path(tmp)/"linked",records)
        learn = discover_numeric(linked)
        all_links, errors = inventory(linked.path)
        if errors or len(all_links)!=2:
            raise ValueError("Expected two validated transfers and no load errors")
        report["active_links"] = learn["registered"]
        start = perf_counter_ns()
        arena = NativeArena()
        created = perf_counter_ns()
        empty = arena.stats()
        start_add = perf_counter_ns()
        for record in records.values():
            arena.add(record["contract"],record["graph"])
        report["arena"] = dict(create_and_load_library_ns=created-start, add_three_graphs_ns=perf_counter_ns()-start_add,
                               empty=empty, populated=arena.stats())
        for name,workload in REFERENCE["SCENARIOS"].items():
            parts = inputs(workload,records)
            bindings = [b for b,_,_ in parts]
            build=[]
            plans=[]
            for links in ([],all_links):
                start=perf_counter_ns()
                plans.append(arena.prepare(parts,links))
                build.append(perf_counter_ns()-start)
            ops = [lambda:python_run(independent,parts),lambda:python_run(linked,parts),
                   lambda:plans[0].run(bindings),lambda:plans[1].run(bindings)]
            def check(index, calls):
                return verify(calls,workload,records,name,index%2!=0)
            arms=profile(ops,check,repeats)
            if (arms["python_linked"]["calls"] != arms["native_linked"]["calls"]
                    or arms["python_independent"]["calls"] != arms["native_independent"]["calls"]):
                raise ValueError(f"Wrong intermediate trace on {name}")
            report["scenarios"][name] = dict(arms=arms, plan_times_ns=build,
                                             plan_stats=[p.stats() for p in plans],native_kernel=native_loop(plans,bindings))
        report["desktop"]=desktop_check(linked,repeats)
    report["load_after"]=os.getloadavg()
    write_durable(out,report)
    return report


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=STUDY/"timings.json")
    parser.add_argument("--samples",type=int,default=400)
    parser.add_argument("--cpu",type=int)
    args=parser.parse_args()
    if args.out.exists() or args.samples<4 or args.samples%4:
        parser.error("Use a fresh output path and a positive multiple of four samples")
    results=run(args.out,args.samples,args.cpu)
    for scenario,data in results["scenarios"].items():
        print(scenario,{arm:round(v["median_ns"]/1000,3) for arm,v in data["arms"].items()})
