"""Non-gating route segments and allocation-site differences in a disposable generation."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
import gc
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import random
import runpy
from statistics import median
import subprocess
import sys
import tarfile
from time import perf_counter_ns
import tracemalloc

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))


def heap_profile(store,mode):
    # Run the actual deployment worker. Take extra snapshots at its own trace boundaries.
    # Use single-frame allocation sites to match its default tracer in the reported gate.
    start,stop=tracemalloc.start,tracemalloc.stop
    before=after=None
    modules=set()
    def begin():
        nonlocal before,modules
        modules=set(sys.modules)
        start()
        before=tracemalloc.take_snapshot()
    def end():
        nonlocal after
        after=tracemalloc.take_snapshot()
        stop()
    tracemalloc.start,tracemalloc.stop=begin,end
    worker=HERE/"serving-worker.py"
    sys.argv=[str(worker),"--store",str(store),"--mode",mode,"--traced"]
    captured=StringIO()
    try:
        with redirect_stdout(captured):
            runpy.run_path(str(worker),run_name="__main__")
    finally:
        tracemalloc.start,tracemalloc.stop=start,stop
    rows={}
    for stat in after.compare_to(before,"lineno"):
        frame=stat.traceback[-1]
        f=frame.filename
        if f in (str(Path(__file__).resolve()),tracemalloc.__file__):
            continue
        if f.startswith(str(ROOT)+"/"): f=str(Path(f).relative_to(ROOT))
        rows[f"{f}:{frame.lineno}"]=stat.size_diff
    byfile=defaultdict(int)
    for location,size in rows.items():
        byfile[location.rsplit(":",1)[0]]+=size
    w=json.loads(captured.getvalue())
    return dict(heap_delta=w["heap_delta"],backend=w["backend"],native_bytes=w["native_bytes"],
                by_file=dict(byfile),by_site=rows,
                modules_loaded=sorted(m for m in set(sys.modules)-modules if not m.startswith("_")))


def timings(store_path):
    from moc_client import ask_moc
    from moc_ram import RamAdmissions
    import moc_sleep_generation as gen
    canonical=RamAdmissions(store_path)
    prompts=[" || ".join(q) for q in json.loads((HERE/"workload.json").read_bytes())]
    os.environ["ANPM_NATIVE_URL"]="http://127.0.0.1:1"
    os.environ["ANPM_SLEEP_GENERATIONS"]="on"
    def ask(store,prompt):
        r=ask_moc(prompt,desktop_clock="2026-12-12T00:00:00+00:00",grounded=True,
                  admissions_path=store,save=False)
        assert r["route"]=="moc" and r["prompt_rows"]==r["decode_rows"]==0
        return r["context_trace"]["numeric_backend"]
    with gen.serving_store(canonical) as direct:
        assert direct is not canonical
        for _ in range(3):
            for prompt in prompts:
                os.environ["ANPM_SLEEP_GENERATIONS"]="off"
                assert "direct" not in ask(canonical,prompt).lower()
                assert "direct" in ask(direct,prompt).lower()
                os.environ["ANPM_SLEEP_GENERATIONS"]="on"
                assert "direct" in ask(canonical,prompt).lower()
        # No-op and scope-only timings are standalone controls. The public no-lease arm
        # uses a direct adapter held around this diagnostic, as for an in-flight reader.
        arms=("empty","head","pin","source_epoch","serving_no_work","public_growing","public_direct_pre_pinned","public_leased")
        samples={arm:[] for arm in arms}
        rng=random.Random(82073)
        watched=canonical._sleep_generation_cache[2]
        for i in range(256):
            order=list(arms)
            rng.shuffle(order)
            prompt=prompts[i%len(prompts)]
            for arm in order:
                os.environ["ANPM_SLEEP_GENERATIONS"]="off" if arm=="public_growing" else "on"
                t=perf_counter_ns()
                if arm=="head":
                    gen.head(store_path)
                elif arm=="pin":
                    with gen.pin(store_path): pass
                elif arm=="source_epoch":
                    gen._epoch(store_path,watched)
                elif arm=="serving_no_work":
                    with gen.serving_store(canonical): pass
                elif arm.startswith("public_"):
                    ask(direct if arm=="public_direct_pre_pinned" else canonical,prompt)
                samples[arm].append((perf_counter_ns()-t)/1000)
    return {a:dict(n=len(v),p50_us=median(v),p95_us=sorted(v)[(len(v)*95+99)//100-1],samples_us=v) for a,v in samples.items()}


def run():
    from moc_sleep_generation import benchmark_workspace,source_identity,head,stage_benchmark
    decision=json.loads((HERE/"decision.json").read_bytes())
    primary_hash=sha256((HERE/"results.json").read_bytes()).hexdigest()
    assert decision["primary_report_sha256"]==primary_hash
    q=decision["isolated_qualification"]
    blob=(HERE/decision["arena_file"]).read_bytes()
    assert sha256(blob).hexdigest()==q["arena_sha256"]
    with benchmark_workspace(prefix="anpm-lease-diag-") as tmp:
        store=Path(tmp)
        with tarfile.open(HERE/"serving-seed.tar.gz") as archive:
            archive.extractall(store,filter="data")
        assert source_identity(store)==q["source"]
        stage_benchmark(store,blob,source=q["source"],expected_head=head(store),
                        qualification=dict(q,fixture="disposable isolated diagnostic"))
        modes={}
        env=dict(os.environ,PYTHONHASHSEED="37")
        for mode in ("latency","growing","leased"):
            cmd=[sys.executable,__file__,"--worker",mode,"--store",str(store)]
            result=subprocess.run(cmd,env=env,check=True,capture_output=True,text=True)
            modes[mode]=json.loads(result.stdout)
        growing,leased=modes["growing"],modes["leased"]
        def differences(k):
            d={f:leased[k].get(f,0)-growing[k].get(f,0) for f in set(leased[k])|set(growing[k])}
            return sorted(d.items(),key=lambda pair:abs(pair[1]),reverse=True)[:12]
        return dict(purpose="Non-gating diagnostic, isolated activation using measured primary eligibility; deployment decision stands",
                    primary_sha256=primary_hash,source=q["source"],arena_sha256=q["arena_sha256"],
                    latency=modes.pop("latency"),heap=modes,heap_site_deltas=differences("by_site"),
                    heap_file_deltas=differences("by_file"),
                    leased_only_modules=sorted(set(leased["modules_loaded"])-set(growing["modules_loaded"])),
                    method="256 interleaved repetitions on CPU 2, warm four-prompt cycle; each latency arm timed without tracemalloc. "
                    "Two independent fresh interpreters directly run serving-worker.py with tracemalloc; one per arm, single-frame source sites. "
                    "File and site differences are signed and include runtime imports and cached objects. Excludes untraced native bytes, which are listed separately. No subtraction of p95 quantiles.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--worker",choices=("latency","growing","leased"))
    p.add_argument("--store",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    if 2 in os.sched_getaffinity(0): os.sched_setaffinity(0,{2})
    report=(timings(a.store) if a.worker=="latency" else heap_profile(a.store,a.worker)) if a.worker else run()
    if a.output:
        a.output.write_text(json.dumps(report,indent=2)+"\n")
    else:
        print(json.dumps(report))
