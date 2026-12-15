"""Profile the ordinary public request path in a fresh process with optional generation serving."""
from argparse import ArgumentParser
from decimal import Decimal
from hashlib import sha256
import gc
import json
import os
from pathlib import Path
import random
import resource
from statistics import median
import sys
from time import monotonic_ns, perf_counter_ns
import tracemalloc

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))

def memory():
    fields={}
    for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
        if ":" in line:
            key,val=line.split(":",1)
            if key in ("Pss","Rss"): fields[key]=int(val.split()[0])*1024
    return fields

def main():
    p=ArgumentParser()
    p.add_argument("--store",type=Path,required=True);p.add_argument("--mode",choices=["growing","leased","switch"],required=True)
    p.add_argument("--traced",action="store_true");p.add_argument("--checks",action="store_true")
    p.add_argument("--report-mismatches",action="store_true", help="Return observed case fields for paired comparison")
    p.add_argument("--desktop-auto",action="store_true", help="Use normal desktop generation selection during timed requests")
    args=p.parse_args()
    os.environ["ANPM_NATIVE_URL"]="http://127.0.0.1:1"
    select = "auto" if args.desktop_auto else ("off" if args.mode == "growing" else "on")
    os.environ["ANPM_SLEEP_GENERATIONS"] = "off" if args.mode == "switch" else select
    track = os.environ.get("ANPM_DEPLOYMENT_FOREGROUND")
    if track:
        from moc_sleep_cycle import FOREGROUND_PROTOCOL
        from moc_auto_sleep import _foreground, prepare, resume, status
        assert track == FOREGROUND_PROTOCOL
        # Match the desktop: use default enrollment by canonical store path.
        os.environ.pop("ANPM_AUTO_SLEEP",None)
        os.environ["ANPM_CHECKPOINT_DIR"]=str(args.store.resolve())
        prepare(args.store)
        resume(args.store)
        def idle():
            state=status(args.store)
            return (state["enabled"] and state["phase"]=="waiting for changes" and not state["pending"]
                    and not state["manual_pending"] and not state["last_error"])
        assert idle(), status(args.store)
    from moc_client import ask_moc
    from moc_ram import RamAdmissions
    from moc_native_arena import resident_stats
    prompts=[" || ".join(q) for q in json.loads((HERE/"workload.json").read_bytes())]
    gc.collect()
    if args.traced:tracemalloc.start()
    before=memory()
    heap0=tracemalloc.get_traced_memory()[0] if args.traced else None
    s=RamAdmissions(args.store)
    def ask(prompt,image=None):
        t=perf_counter_ns()
        r=ask_moc(prompt,desktop_clock="2026-12-12T00:00:00+00:00",grounded=True,
                  admissions_path=s,save=False,image=image)
        elapsed=(perf_counter_ns()-t)/1000
        assert r["route"]=="moc" and r["prompt_rows"]==r["decode_rows"]==0, r.get("reason")
        return r,elapsed
    if args.mode=="switch":
        for prompt in prompts:ask(prompt)
        os.environ["ANPM_SLEEP_GENERATIONS"]=select
    first,activation=ask(prompts[0])
    backend=first["context_trace"]["numeric_backend"]
    direct="direct" in backend.lower()
    assert direct==(args.mode!="growing"),(args.mode,backend,getattr(s,"sleep_generation_error",None))
    for _ in range(3):
        for prompt in prompts:ask(prompt)
    samples=[]
    shuffled=list(prompts)
    generator=random.Random(4431)
    for round_index in range(32):
        if track and round_index == 31:
            last_round_start = monotonic_ns()
        generator.shuffle(shuffled)
        for prompt in shuffled:samples.append(ask(prompt)[1])
    gc.collect()
    heap=tracemalloc.get_traced_memory()[0]-heap0 if args.traced else None
    after=memory()
    if args.traced:tracemalloc.stop()
    tracking={}
    if track:
        busy, latest = _foreground(args.store)
        advanced = not busy and last_round_start <= latest <= monotonic_ns()
        idle_after = idle()
        assert advanced and idle_after, (latest, last_round_start, status(args.store))
        tracking["foreground"]=dict(protocol=track,marker_advanced=advanced,idle_before=True,
                                    idle_after=idle_after,timed_requests=len(samples))
    original=resident_stats(s) or {}
    native=original.get("arena_reserved",0)+original.get("plan_reserved",0)
    served_digest = None
    if direct:
        from moc_sleep_generation import pin, serving_store
        with pin(s.path) as generation:
            served_digest = sha256(generation.read()).hexdigest()
        with serving_store(s) as active:
            native+=active.image.stats()["usable_bytes"]
            other=resident_stats(active) or {}
            native+=other.get("arena_reserved",0)+other.get("plan_reserved",0)
    results={}
    if args.checks:
        panel=json.loads((HERE/"deployment-cases.json").read_bytes())
        pair,_=ask(panel["pair"]["prompt"]);t=pair["context_trace"]
        if not args.report_mismatches:
            assert [a.split()[0] for a in t["answers"]]==panel["pair"]["values"]
        results["pair"]={k:t[k] for k in ("answers","visits","numeric_transfers","schedule")}
        c=panel["equality"];r,_=ask(c["prompt"],str(ROOT/c["image"]))
        steps={s["op"]:s for s in r["planner"]["steps"]}
        o=steps["gather"]["outputs"]
        label, branch = r["phrase_learning"]["label"], steps["compare_temperature"]["value"]
        if not args.report_mismatches:
            assert label=="LT" and branch is False
            assert (int(o["temperature"]),int(o["bag_count"]),Decimal(str(o["subtotal"])))==(c["temperature"],c["bags"],Decimal(c["subtotal"]))
        results["equality"]=dict(outputs=o,answer=r["answer"],branch=branch,label=label)
    if args.desktop_auto:
        from moc_sleep_generation import head
        cached = getattr(s, "_sleep_generation_cache", None)
        tracking.update(generation_mode=select, serving_head=head(args.store),
                        consulted_generation=cached[0] if cached else None)
    print(json.dumps(dict(mode=args.mode,traced=args.traced,arena_sha256=served_digest,native_bytes=native,heap_delta=heap,
        baseline_memory=before,final_memory=after,pss_delta=after["Pss"]-before["Pss"],
        rss_delta=after["Rss"]-before["Rss"],peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,
        public_p50_us=median(samples),public_p95_us=sorted(samples)[(95*len(samples)+99)//100-1],
        public_us=samples,first_request_us=activation,backend=backend,cases=results,teacher_positions=0,**tracking)))
if __name__=="__main__": main()
