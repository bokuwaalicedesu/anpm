"""Prepare authenticated frozen inputs, run a C++ process per replicate, and summarize paired timings."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import runpy
from statistics import median
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIOR = HERE.parent / "2026-12-12-direct-consolidation"
sys.path.insert(0, str(ROOT / "scripts"))
from moc_dendrite_numeric import NumericalRequest
from moc_native_arena import library_path
from moc_numeric_desktop import bind_parts, schedule
from moc_ram_guard import guarded_training
from moc_sleep_dispatch import DirectStore

LAYOUTS = ("local", "percentage_amount+rate_fraction")
PHASES = ("lookup_and_execute", "lookup", "prebound_execute")
ORDINARY_ANSWERS = ((20,220), (72,72), (180,30), (30,150))


def hash_file(path):
    return sha256(path.read_bytes()).hexdigest()


def requests(store, questions):
    lines, data = [], []
    for question_set, answers in zip(questions, ORDINARY_ANSWERS, strict=True):
        parts = bind_parts(question_set, store)
        request = NumericalRequest(store)
        order = schedule(parts, request, store.numeric_ports)
        ordered = [parts[i] for i in order]
        plan = store.image.prepare(ordered, request.by_target, store.path)
        wires = [[getattr(w, name) for name, _ in w._fields_] for w in plan.wires]
        lines.append(str(len(wires)))
        for i, (digest, call, b) in enumerate(zip(plan.ids, plan.calls, plan.bound.inputs, strict=True)):
            fields = (digest, call.kind, b.base.num, b.base.den, b.param.num, b.param.den, b.unit, answers[order[i]])
            lines.append(" ".join(map(str, fields)))
        lines.extend(" ".join(map(str, w)) for w in wires)
        data.append(dict(questions=question_set, expected=answers, execution_order=order,
                         contract_ids=plan.ids, wires=wires, abi_request_buffer_bytes=plan.buffer_bytes()))
    return "\n".join(lines)+"\n", data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=HERE / "native-results.json")
    cli.add_argument("--cpu", type=int, default=2)
    cli.add_argument("--smoke", action="store_true", help="One short process for compilation and input verification.")
    args = cli.parse_args()
    if args.smoke and args.output == HERE / "native-results.json":
        cli.error("Choose a separate output for the smoke check.")
    os.environ["ANPM_AUTO_SLEEP"] = "off"
    old = runpy.run_path(str(PRIOR/"study.py"))
    seed = PRIOR / "serving-seed.tar.gz"
    assert hash_file(seed) == json.loads((PRIOR/"input.json").read_bytes())["portable_sha256"]
    topology = json.loads((PRIOR/"topology.json").read_bytes())
    repeats,pairs,passes = (1,2,4) if args.smoke else (9,21,512)
    with tempfile.TemporaryDirectory(prefix="anpm-native-graph-") as temporary, guarded_training() as guard:
        folder = Path(temporary)
        source = folder / "pathways"
        source.mkdir()
        with tarfile.open(seed) as archive:
            archive.extractall(source, filter="data")
        roots, _, layouts = old["build_images"](source, folder)
        assert len(roots) == 15
        provenance = {}
        spec = folder/"input-cases.txt"
        baseline = None
        for name, expected_size in zip(LAYOUTS, (766,756), strict=True):
            obj = layouts[name]
            assert obj["sha256"] in topology and topology[obj["sha256"]]["charges"] == obj["charges"]
            assert len(obj["path"].read_bytes()) == expected_size and not obj["nested"]
            adapter = DirectStore(source, obj["path"].read_bytes())
            try:
                bundle = requests(adapter, old["WORKLOAD"])
            finally:
                adapter.close()
            if baseline is not None and bundle != baseline:
                raise AssertionError("Different public inputs bound for challenger")
            baseline = bundle
            provenance[name] = {k:obj[k] for k in ("sha256","bytes","charges","helpers")}
        spec.write_text(baseline[0])
        lib = library_path().resolve()
        compiler = os.environ.get("CXX","g++-13")
        binary = folder/"native-benchmark"
        cmd = [compiler,"-std=c++20","-O3","-DNDEBUG","-Wall","-Wextra","-Werror",
               "-I"+str(ROOT/"include"),str(HERE/"graph-latency.cpp"),str(lib),
               "-Wl,-rpath,"+str(lib.parent),"-o",str(binary)]
        subprocess.run(cmd, check=True)
        workers = []
        for rep in range(repeats):
            guard.check()
            output = subprocess.check_output(["taskset","-c",str(args.cpu),str(binary),
                *(str(layouts[name]["path"]) for name in LAYOUTS),str(spec),str(rep),str(pairs),str(passes)], text=True)
            samples, per_case, images = [], [], []
            for line in output.splitlines():
                tag, *numbers = line.split()
                values = list(map(int,numbers))
                if tag == "case":
                    i,visits,operations,local_descents,shared_descents = values
                    per_case.append(dict(case=i, visits=visits, operations=operations, local_descents=local_descents,
                                         shared_descents=shared_descents, logical_trace_equal=True))
                elif tag == "image":
                    arm, size, capacity, scratch = values
                    images.append(dict(layout=LAYOUTS[arm], size=size, allocator_capacity=capacity,
                                       native_scratch=scratch))
                elif tag == "pair":
                    phase,index,first,local,shared,checksum = values
                    samples.append(dict(phase=PHASES[phase], pair=index, first=LAYOUTS[first],
                                        local_ns=local, shared_ns=shared, checksum=checksum))
                else:
                    raise ValueError("Unknown native output: "+line)
            assert len(samples)==pairs*3 and len(per_case)==4 and len(images)==2
            workers.append(dict(index=rep, pairs=samples, traces=per_case, images=images))
        block_requests = 4*passes
        summary = {}
        for phase in PHASES:
            medians = []
            for worker in workers:
                rows = [s for s in worker["pairs"] if s["phase"]==phase]
                medians.append(dict(local=median(s["local_ns"]/block_requests for s in rows),
                                    shared=median(s["shared_ns"]/block_requests for s in rows),
                                    paired_difference_ns=median((s["shared_ns"]-s["local_ns"])/block_requests for s in rows),
                                    paired_increase_pct=median(100*(s["shared_ns"]/s["local_ns"]-1) for s in rows)))
            pct = [s["paired_increase_pct"] for s in medians]
            summary[phase] = dict(per_process=medians,**{k:median(m[k] for m in medians) for k in medians[0]},
                                  min_paired_increase_pct=min(pct),max_paired_increase_pct=max(pct))
        info = dict(protocol_sha256=hash_file(HERE/"native-protocol.md"), source_sha256=hash_file(HERE/"graph-latency.cpp"),
                    preparer_sha256=hash_file(Path(__file__)),binary_sha256=hash_file(binary),seed_sha256=hash_file(seed),
                    native_library_sha256=hash_file(lib),compiler=subprocess.check_output([compiler,"--version"],text=True).splitlines()[0],
                    kernel=platform.release(),cpu=args.cpu,model=next(l.split(":",1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name")),
                    smt_siblings=Path(f"/sys/devices/system/cpu/cpu{args.cpu}/topology/thread_siblings_list").read_text().strip())
        result = dict(environment=info, layouts=provenance, workload=baseline[1], native_workload_sha256=hash_file(spec),
                      process_count=repeats,pairs_per_phase=pairs,requests_per_block=block_requests,units="ns per two-clause request",
                      neural_positions=0,summary=summary,raw=workers)
        args.output.write_text(json.dumps(result,indent=2)+"\n")
        for k,s in summary.items():
            print(k, *(f"{s[x]:.3f}" for x in ("local","shared","paired_increase_pct","min_paired_increase_pct","max_paired_increase_pct")))
        print(workers[0]["images"], workers[0]["traces"])

if __name__ == "__main__":
    main()
