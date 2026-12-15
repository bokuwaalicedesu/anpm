"""Compare public execution, kernel and serving memory for checked, isolated store images."""
import argparse
import ctypes as C
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
import gc
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
import resource
import runpy
import shutil
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns
import tracemalloc
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PREVIOUS = HERE.parent / "2026-12-12-sleep-selection"
sys.path.insert(0,str(ROOT/"scripts"))
OLD = runpy.run_path(str(PREVIOUS/"study.py"))
from moc_client import ask_moc
from moc_context_links import resolve, contract_id
from moc_dendrite_numeric import NumericalRequest, values, numeric_ports
from moc_native_arena import NativeArena, NativeRangeError, resident_stats, library_path
from moc_numeric_desktop import bind_parts, schedule
from moc_ram import RamAdmissions, Packed, encode, evidence_fields, executable_fields
from moc_ram_guard import guarded_training
from moc_sleep import load_roots, discover, candidates, pack, describe
from moc_sleep_dispatch import DirectStore

CLOCK = "2026-12-12T00:00:00+00:00"
WORKLOAD = json.loads((HERE/"workload.json").read_text())
SCALE = 128
SEED = 129401

def digest(file):
    return sha256(Path(file).read_bytes()).hexdigest()

def write(file, data):
    temporary = file.with_suffix(file.suffix+".tmp")
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    os.replace(temporary,file)

def tail(samples):
    return sorted(samples)[(len(samples)*95 + 99)//100-1]

def read_expander(path):
    lib = C.CDLL(str(path))
    u = C.c_uint
    byte_ptr = C.POINTER(C.c_ubyte)
    lib.sleep_snapshot.argtypes = [C.c_char_p,C.c_size_t]
    lib.sleep_snapshot.restype = C.c_void_p
    lib.sleep_capacity.argtypes = [C.c_void_p]
    lib.sleep_capacity.restype = C.c_size_t
    lib.sleep_release.argtypes = [C.c_void_p]
    lib.sleep_release.restype = None
    lib.sleep_expand.argtypes = [C.c_void_p,C.c_size_t,C.c_char_p,byte_ptr,byte_ptr,u,C.POINTER(u)]
    lib.sleep_expand.restype = C.c_int
    return lib

class ExpandedStore(RamAdmissions):
    """Same growing store, with the earlier expanding reader as a serving overlay."""
    __slots__ = ("reader","canonical")
    def __init__(self,canonical,lib,blob):
        self.canonical = canonical
        self.__dict__ = canonical.__dict__
        self.reader = OLD["ShadowStore"](canonical.path,lib,blob)
    def _execution(self,key):
        packed = self.reader.raw(key)
        if packed is None:
            return self.canonical._execution(key)
        return dict(**executable_fields(packed),numeric_qualified=packed.numeric_qualified)

def store_for(path, arm, image_file=None, lib=None):
    canonical = RamAdmissions(path)
    if arm=="growing":
        return canonical
    if arm=="expanded":
        return ExpandedStore(canonical,lib,image_file.read_bytes())
    if arm=="direct":
        return DirectStore(path,image_file.read_bytes(),canonical=canonical)
    raise ValueError(f"Unrecognized arm {arm}")

def public(store, prompt, image=None):
    return ask_moc(prompt,desktop_clock=CLOCK,admissions_path=store,grounded=True,
                   image=str(image) if image else None,save=False)

def signature(run):
    trace=run["context_trace"]
    assert run["route"]=="moc" and run["prompt_rows"]==run["decode_rows"]==0,run.get("reason")
    return {k:trace[k] for k in ("answers","schedule","numeric_transfers","visits")}

def timed(store,prompt):
    t=perf_counter_ns()
    run=public(store,prompt)
    elapsed=(perf_counter_ns()-t)/1000
    if run.get("route")!="moc" or run["prompt_rows"] or run["decode_rows"]:
        raise RuntimeError("Numeric benchmark escaped the local route")
    return elapsed

def kernel(store):
    parts=bind_parts(WORKLOAD[0],store)
    request=NumericalRequest(store)
    order=schedule(parts,request,getattr(store,"numeric_ports",numeric_ports))
    ordered=[parts[i] for i in order]
    if isinstance(store,DirectStore):
        active=store.image.prepare(ordered,request.by_target,store.path)
        active.run()
        descents=active.descents.value
        buffers=active.buffer_bytes()
    else:
        live={contract_id(c):c for _,c,_ in ordered}
        links=[link for target,c in live.items() for link in request.by_target.get(target,())
               if link.parent in live and resolve(store.path,live[link.parent],link.role,c,link.input_type,link.output_type)]
        # Separate prepared instance for native-only timing. The serving memory
        # samples are in fresh processes which never allocate this duplicate plan.
        plan=NativeArena().prepare(ordered,links)
        active=plan.bind([b for b,_,_ in ordered])
        active.execute()
        descents=0
        buffers=sum(C.sizeof(v) for v in (active.inputs,active.events,active.count,active.operations))
    repetitions=128
    us=[active.clock_runs(repetitions)/repetitions/1000 for _ in range(31)]
    return dict(p50_us=median(us),p95_us=tail(us),samples_us=us,clock_repetitions=repetitions,
                c_abi_buffers_bytes=buffers,evaluated_helper_descents=descents)

def process_mem():
    fields={}
    for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
        if ":" in line:
            k,v=line.split(":",1)
            if k in ("Rss","Pss","Private_Dirty","Private_Clean"):
                fields[k]=int(v.split()[0])*1024
    return fields

def memory_worker(path,arm,blob,libpath,traced):
    from moc_sleep_direct import _library as direct_library
    from moc_native_arena import _load
    from moc_client import _engine
    # Equalize deployment-independent lazy code imports. Keep per-store caches cold.
    _load(library_path())
    direct_library(library_path())
    lib=read_expander(libpath)
    _engine()
    gc.collect()
    if traced: tracemalloc.start()
    before=process_mem()
    heap_before=tracemalloc.get_traced_memory()[0] if traced else None
    store=store_for(path,arm,blob,lib)
    prompts=[" || ".join(q) for q in WORKLOAD]
    for _ in range(3):
        for prompt in prompts: public(store,prompt)
    gc.collect()
    current,peak=tracemalloc.get_traced_memory() if traced else (None,None)
    after=process_mem()
    if traced: tracemalloc.stop()
    native=resident_stats(store) or {}
    image=store.image.stats() if arm=="direct" else {
        "requested_bytes": store.reader.size if arm=="expanded" else 0,
        "usable_bytes":store.reader.capacity if arm=="expanded" else 0,"plan_bytes":0}
    return dict(arm=arm,traced=traced,heap_delta=current-heap_before if traced else None,
                heap_peak_delta=peak-heap_before if traced else None,process_before=before,process_after=after,
                process_delta={k:after[k]-before[k] for k in after},native=native,image=image,
                canonical_resident_bytes=store.measure()["resident_bytes"])

def record_memory(temporary,path,items,libpath):
    raw={}
    for key,(arm,_,file,_) in items.items():
        profiles=[]
        for traced in (True,False,False,False):
            out=temporary/"memory.json"
            subprocess.run([sys.executable,__file__,"--memory",arm,"--store",str(path),
                            "--blob",str(file or libpath),"--lib",str(libpath),"--output",str(out),
                            *(["--traced"] if traced else [])],check=True,
                           env=dict(os.environ,PYTHONHASHSEED="37"))
            profiles.append(json.loads(out.read_text()))
        python=profiles[0]
        native=python["image"]["usable_bytes"]+python["native"].get("arena_reserved",0)+python["native"].get("plan_reserved",0)
        pss=[x["process_delta"]["Pss"] for x in profiles if not x["traced"]]
        rss=[x["process_delta"]["Rss"] for x in profiles if not x["traced"]]
        raw[key]=dict(profiles=profiles,pss_median=int(median(pss)),rss_median=int(median(rss)),
                      pss_min=min(pss),pss_max=max(pss),image=python["image"],native=python["native"],
                      measured_native_bytes=native,
                      accounted_resident_bytes=python["heap_delta"]+native,
                      canonical_resident_bytes=python["canonical_resident_bytes"])
    return raw

def build_images(path,temporary,*,scan_order=None):
    roots=load_roots(path)
    order=json.loads((HERE/"scan.json").read_text())["scan_order"] if scan_order is None else scan_order
    if scan_order is not None and (len(order)!=len(set(order)) or any(r.key.hex() not in order for r in roots)):
        raise ValueError("Captured scan order does not cover the benchmark roots")
    groups=discover(roots,priority={key:i for i,key in enumerate(order)}) if all(r.key.hex() in order for r in roots) else discover(roots)
    layouts={}
    seen=set()
    for names,nested in candidates(groups):
        blob,charges=pack(roots,groups,names,nested)
        sig=sha256(blob).hexdigest()
        if sig in seen: continue
        seen.add(sig)
        layout=("nested_" if nested else "")+"+".join(sorted(names)) if names else "local"
        file=temporary/(layout+".bin")
        file.write_bytes(blob)
        layouts[layout]=dict(path=file,bytes=len(blob),sha256=sig,helpers=list(names),
                             nested=nested,charges=charges)
    return roots,groups,layouts

def materialize(store,c):
    record=store.lookup_execution(c)
    if record is None:return None
    if "graph" in record:
        g=record["graph"]
        return dict(program=list(record["program"]),graph={**g,"nodes":list(g["nodes"])},
                    numeric_qualified=record["numeric_qualified"])
    return record

def preflight(items,roots,ref):
    prompts=[" || ".join(q) for q in WORKLOAD]
    references=[signature(public(ref,p)) for p in prompts]
    proofs={}
    for key,(arm,layout,file,store) in items.items():
        for r in roots:
            if materialize(store,r.contract)!=materialize(ref,r.contract):
                raise AssertionError(f"Logical root differs for {key} and {r.contract}")
        for p,truth in zip(prompts,references):
            run=public(store,p)
            if signature(run)!=truth:
                raise AssertionError(f"Public trace mismatch in {key}")
            if arm=="direct" and run["context_trace"]["numeric_backend"]!="C++ direct shared helpers":
                raise AssertionError(f"Direct call bypassed its numerical backend: {key}")
        proofs[key]=dict(logical_roots=len(roots),public_workloads=len(prompts))
    return proofs,references

def timings(items, baseline="growing"):
    prompts=[" || ".join(q) for q in WORKLOAD]
    ref=items[baseline][3]
    for _,_,_,store in items.values():
        for _ in range(3):
            for p in prompts: timed(store,p)
    cal=[tail([timed(ref,prompts[i%len(prompts)]) for i in range(64)]) for _ in range(5)]
    tol=max(.05,2*(max(cal)-min(cal))/median(cal))
    samples={k:[] for k in items}
    keys=list(samples)
    rng=random.Random(SEED)
    for i in range(SCALE):
        rng.shuffle(keys)
        for key in keys:
            samples[key].append(timed(items[key][3],prompts[i%len(prompts)]))
    return cal,tol,samples

def grade_native(store,root,x,y):
    c=root.contract
    g=store.lookup_execution(c)["graph"]
    param="parameter" if c["domain"]=="purchase_adjustment" else "rate"
    b={"base":x,param:y,"unit":"USD" if param=="parameter" else "litres"}
    try:
        if isinstance(store,DirectStore):
            result=store.image.prepare([(b,c,g)],{},store.path).run()
        else:
            result=NativeArena().prepare([(b,c,g)],[]).run([b])
        return {"value":str(result[0]["value"])}
    except NativeRangeError:
        return {"range_error":True}

def public_observation(run):
    planner=run.get("planner") or {}
    return dict(answer=run.get("answer"),route=run.get("route"),route_kind=run.get("route_kind"),
                prompt_rows=run.get("prompt_rows"),decode_rows=run.get("decode_rows"),
                branch=[{k:v for k,v in s.items() if k in ("op","status","value","comparison","outputs")}
                        for s in planner.get("steps",[]) if s["op"] in ("compare_temperature","branch_true","branch_false","gather")],
                phrase=(run.get("phrase_learning") or {}).get("label"),
                transfers=(run.get("context_trace") or {}).get("numeric_transfers",[]),
                subtasks=[{k:s.get(k) for k in ("question_number","answered_by","answer","decision")}
                          for s in run.get("subtasks",[])])

def bound_payload(prompt,reference,kwargs):
    fields={k:v for k,v in kwargs.items() if k!="on_event"}
    return json.loads(json.dumps(dict(prompt=prompt,reference=reference,options=fields),default=str,sort_keys=True))

def fallback_case(path,arm,layout,lib,case,partial,expectations,*,scan_order=None):
    import moc_client
    root=next((r for r in load_roots(path) if r.contract.get("operation")=="increased_final"),None)
    if partial:
        if root is None: raise RuntimeError("Expected an increase record before selective removal")
        (path/(root.key.hex()+".apm")).unlink()
    with tempfile.TemporaryDirectory() as tmp:
        cand=build_images(path,Path(tmp),scan_order=scan_order)[2]
        if arm!="growing" and layout not in cand:
            raise ValueError("Unavailable layout on the reduced controlled snapshot")
        store=store_for(path,arm,cand[layout]["path"] if arm!="growing" else None,lib)
        from moc_dendrite_handoff import enqueue
        discovery_jobs = []
        def submit_discovery(*args, **kwargs):
            job=enqueue(*args, **kwargs)
            if job is not None: discovery_jobs.append(job)
            return job
        observed=[]
        actual=moc_client.native_control
        def capture(prompt,reference,**kwargs):
            payload=bound_payload(prompt,reference,kwargs)
            if expectations is None:
                raw=actual(prompt,reference,**kwargs)
            else:
                want=expectations[len(observed)]
                if payload!=want["payload"]:
                    raise AssertionError("Different teacher payload; refusing to replay response")
                raw=want["raw"]
            observed.append(dict(payload=payload,raw=raw))
            return raw
        prompt=" || ".join(case) if partial else case["prompt"]
        with patch.object(moc_client,"native_control",capture), patch("moc_dendrite_handoff.enqueue",submit_discovery):
            out=public_observation(public(store,prompt,None if partial else ROOT/case["image"]))
        for job in discovery_jobs:
            if not job.result(timeout=120):
                raise RuntimeError("Isolated discovery did not finish")
        new_record={}
        if partial and (checkpoint:=path/(root.key.hex()+".apm")).is_file():
            rec=Packed.read(checkpoint,root.key)
            new_record={"name":checkpoint.name,"contract":rec.contract.hex(),"program":rec.program.hex(),
                        "nodes":rec.nodes.hex(),"edges":rec.edges.hex(),"provenance":evidence_fields(rec.provenance)}
        if len(observed)!=1: raise AssertionError(f"Expected one fallback, obtained {len(observed)}")
        if partial:
            assert observed[0]["payload"]["prompt"]==case[1]
            assert out["subtasks"][0]["answered_by"]=="anpm" and out["subtasks"][0]["answer"].startswith("70 litres")
        assert observed[0]["raw"]["route"]=="inkling" and observed[0]["raw"]["prompt_rows"]>0
        if not partial:
            assert out["route"]=="inkling" and observed[0]["payload"]["prompt"]==case["prompt"]
        counts=sum(x["raw"]["prompt_rows"]+x["raw"]["decode_rows"] for x in observed)
        return dict(observation=out,teacher_positions_measured=counts if expectations is None else 0,
                    recorded_reference_positions=counts,requests=observed,new_record=new_record,
                    dendrites_after={p.name:digest(p) for p in (path/"context-links").glob("*.acl")},
                    active_dendrites_sha256=digest(path/"context-links/active-expressions.bin"),
                    pathway_hashes={f.name:digest(f) for f in path.glob("*.apm")})

def heldout(path,ref,target,arm,layout,lib,roots,reference_teacher=None,*,scan_order=None):
    panel=json.loads((HERE/"sealed.json").read_text())
    checks=[]
    for r in roots:
        if not r.pattern: continue
        reference_graph=executable_fields(r.record)["graph"]
        for x,y in panel["numeric_inputs"]:
            expected=grade_native(ref,r,x,y)
            actual=grade_native(target,r,x,y)
            exact=values(reference_graph,r.contract,Fraction(x),Fraction(y))[-1]
            checks.append(dict(name=r.contract["operation"],inputs=[x,y],exact=str(exact),observed=actual,
                passed=actual==expected and ("range_error" in actual or Fraction(actual["value"])==exact)))
    checks.append(dict(name="Unknown digest",passed=target.lookup_execution(panel["absent_contract"]) is None))
    for case in panel["public_pairs"]:
        p=" || ".join(case["clauses"])
        baseline=signature(public(ref,p)); challenge=signature(public(target,p))
        checks.append(dict(name="Changed contents of public request",prompt=p,answers=challenge["answers"],
             passed=challenge==baseline and [s.split()[0] for s in challenge["answers"]]==case["values"]))
    for key in ("oven_equal","oven_changed","clarification"):
        case=panel[key]
        img=ROOT/case["image"] if "image" in case else None
        base=public_observation(public(ref,case["prompt"],img))
        result=public_observation(public(target,case["prompt"],img))
        ok=result==base and result["route"]=="moc" and result["prompt_rows"]==result["decode_rows"]==0
        if img:
            b={s["op"]:s for s in result["branch"]}
            output=b["gather"]["outputs"]
            ok=ok and result["phrase"]=="LT" and b["compare_temperature"]["value"] is case["choice"]
            ok=ok and tuple(map(Decimal,map(str,(output["temperature"],output["bag_count"],output["subtotal"]))))==tuple(map(Decimal,map(str,case["values"])))
        checks.append(dict(name=key,observation=result,passed=bool(ok)))
    fallback={}
    for key in ("ambiguous","partial"):
        sets=[]
        for j,mode in enumerate(("growing",arm)):
            with tempfile.TemporaryDirectory() as tmp:
                work=Path(tmp)/"store"
                shutil.copytree(path,work)
                oracle=sets[0]["requests"] if sets else (reference_teacher or {}).get(key)
                sets.append(fallback_case(work,mode,layout,lib,panel[key],key=="partial",oracle,scan_order=scan_order))
        foo,bar=sets
        # Admissions include the real UTC time at which each independent worker
        # checked the equation. Compare every other evidence field, logical byte
        # and stable identity, then check the runtime's durable dendrite state.
        import copy
        old_heads,new_heads=dict(foo["pathway_hashes"]),dict(bar["pathway_hashes"])
        receipt_ok=True
        stamps=[]
        if key=="partial":
            normal,actual=copy.deepcopy(foo["new_record"]),copy.deepcopy(bar["new_record"])
            if not normal or not actual: raise AssertionError("Missing new admission in a mixed request")
            for row in (normal,actual):
                stamp=row["provenance"].pop("validated_at_utc")
                if datetime.fromisoformat(stamp).utcoffset().total_seconds()!=0:
                    raise ValueError("Invalid UTC validation timestamp")
                stamps.append(stamp)
            old_heads.pop(normal["name"])
            new_heads.pop(actual["name"])
            receipt_ok=(normal==actual and normal["provenance"]["teacher_request_id"]==foo["requests"][0]["raw"]["id"]
                        and normal["provenance"]["teacher_answer_sha256"]==sha256(foo["requests"][0]["raw"]["answer"].encode()).hexdigest())
        preserved=(foo["observation"]==bar["observation"] and old_heads==new_heads and receipt_ok and
                   foo["dendrites_after"]==bar["dendrites_after"] and foo["active_dendrites_sha256"]==bar["active_dendrites_sha256"])
        checks.append(dict(name=key,passed=preserved,unchanged_prior_payloads=old_heads==new_heads,
             teacher_and_new_computation_equal=receipt_ok,utc_validation_times=stamps,
             answering_route=foo["observation"]["route"],fallback_payload=bar["requests"][0]["payload"]))
        fallback[key]=dict(control=foo,candidate=bar)
    return checks,fallback

def run(args):
    if args.blocks!=SCALE: raise ValueError(f"Published study uses exactly {SCALE} blocks")
    if args.output.resolve().is_relative_to(args.store.resolve()):
        raise ValueError("Report must be written outside the source")
    hashes={p.name:digest(p) for p in [HERE/"protocol.md",HERE/"workload.json",HERE/"sealed.json"]}
    for line in (HERE/"predeclared.sha256").read_text().splitlines():
        expected,file=line.split(None,1)
        assert hashes[Path(file).name]==expected
    with tempfile.TemporaryDirectory(prefix="anpm-direct-study-") as tmp, guarded_training() as guard:
        t=Path(tmp)
        path=t/"pathways"
        shutil.copytree(args.store,path)
        roots,groups,layouts=build_images(path,t)
        started=perf_counter_ns()
        lib=OLD["library"](t)
        libpath=t/"sleep-expand.so"
        control=store_for(path,"growing")
        items={"growing":("growing","local",None,control)}
        for arm in ("expanded","direct"):
            for layout,x in layouts.items():
                items[f"{arm}:{layout}"]=(arm,layout,x["path"],store_for(path,arm,x["path"],lib))
        rows=[]
        guards=[]
        def reject_teacher(*a,**kw):
            raise AssertionError("Unexpected teacher request during numerical timing")
        with patch("moc_client.native_control",reject_teacher):
            preflight_checks,ref=preflight(items,roots,control)
            guards.append(guard.check())
            print("Public and numerical payload preflight passed. Measuring balanced public calls.",flush=True)
            cal,tol,samples=timings(items)
            for key in items:
                print(key,round(tail(samples[key]),2),flush=True)
            limit=tail(samples["growing"])*(1+tol)
            kernel_receipts={key:kernel(item[3]) for key,item in items.items()}
        print("Measuring serving memory in 44 fresh worker processes.",flush=True)
        mem=record_memory(t,path,items,libpath)
        guards.append(guard.check())
        for key,(arm,layout,file,store) in items.items():
            m=mem[key]
            current=samples[key]
            old=mem["growing"]
            peer=mem.get(arm+":local",old)
            smaller=arm!="growing" and m["image"]["usable_bytes"]<peer["image"]["usable_bytes"]
            better=m["accounted_resident_bytes"]<old["accounted_resident_bytes"]
            physical=m["pss_max"]+4096<=old["pss_min"]
            quick=tail(current)<=limit
            eligible=(arm=="growing" or (smaller and better and physical and quick))
            reasons=[]
            if arm=="growing": reasons=["Current public runtime; control"]
            else:
                if not quick: reasons.append("Public p95 exceeds control tolerance")
                if not smaller: reasons.append("No allocator savings relative to local definitions in this arm")
                if not better: reasons.append("Charged serving heap and native capacities exceed or tie the control")
                if not physical: reasons.append("Untraced PSS ranges show no separated one-page gain")
                if eligible: reasons.append("Serving cost and latency gates passed; subject to sealed checks")
            k=kernel_receipts[key]
            rows.append(dict(id=key,arm=arm,layout=layout,label=key.replace(":"," · ").replace("_"," "),eligible=eligible,
                 reason=". ".join(reasons),packed_bytes=m["image"]["requested_bytes"],usable_native_image_bytes=m["image"]["usable_bytes"],
                 measured_native_bytes=m["measured_native_bytes"],accounted_resident_bytes=m["accounted_resident_bytes"],
                 public_p50_us=median(current),public_p95_us=tail(current),kernel_p50_us=k["p50_us"],kernel_p95_us=k["p95_us"],
                 pss_median=m["pss_median"],rss_median=m["rss_median"],limit_us=limit,
                 charges=layouts[layout]["charges"] if file else None,helpers=layouts[layout]["helpers"] if file else [],
                 native_scratch_bytes=m["image"].get("scratch_bytes"),abi_buffers_bytes=k["c_abi_buffers_bytes"],
                 logical_roots_checked=len(roots),helper_descents=k["evaluated_helper_descents"]))
        winner=min((r for r in rows if r["eligible"]),key=lambda r:(r["accounted_resident_bytes"],len(r["helpers"]),r["id"]))
        smallest=min((r for r in rows if r["arm"]=="direct"),key=lambda r:(r["packed_bytes"],len(r["helpers"])))
        assessment=winner if winner["arm"]!="growing" else smallest
        print("Provisional winner",winner["id"],"testing held-out behavior for",assessment["id"],flush=True)
        candidate=items[assessment["id"]][3]
        checks,transcripts=heldout(path,control,candidate,assessment["arm"],assessment["layout"],lib,roots)
        passed=all(c["passed"] for c in checks)
        decision=winner if passed else rows[0]
        positions=sum(v["control"]["teacher_positions_measured"] for v in transcripts.values())
        host=guard.check()
        guards.append(host)
        report=dict(summary=dict(winner=decision["id"],provisional_winner=winner["id"],
                    challenger=assessment["id"],candidate_count=len(rows),layouts=len(layouts),roots=len(roots),
                    checks_passed=sum(c["passed"] for c in checks),checks_total=len(checks),published=False,
                    teacher_positions_for_search=0,teacher_positions_for_control=positions,
                    public_hits_per_arm=len(samples["growing"]),p95_limit_us=limit,
                    reason=decision["reason"] if winner["arm"]!="growing" else
                    "Retain the growing control. No alternative passed every resident-memory and public latency gate."),
                    protocol=dict(predeclared=hashes,random_seed=SEED,tolerance=tol,calibration_us=cal,
                                  blocks=SCALE,cpu=sorted(os.sched_getaffinity(0)),clock=CLOCK,python=sys.version,
                                  platform=platform.platform(),image_inputs={k:digest(ROOT/v["image"]) for k,v in json.loads((HERE/"sealed.json").read_text()).items() if isinstance(v,dict) and "image" in v},
                                  compiler=subprocess.check_output(["g++-13","--version"],text=True).splitlines()[0]),
                    candidates=rows,checks=dict(public_setup=preflight_checks,sealed=checks,selected=assessment["id"],
                            reference_traces=ref,teacher_controls=transcripts),
                    measurements=dict(public_us=samples,kernels=kernel_receipts,memory=mem,
                                      peak_benchmark_process_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                      simultaneous_blob_payload_bytes=sum(x["bytes"] for x in layouts.values())*2,
                                      whole_study_seconds=(perf_counter_ns()-started)/1e9,headroom=guards),
                    discovery=dict(groups=describe(groups),teacher_positions=0,
                              layouts={k:{j:v for j,v in spec.items() if j!="path"} for k,spec in layouts.items()}),
                    source_hashes={str(p.relative_to(ROOT)):digest(p) for p in
                        (HERE/"study.py",PREVIOUS/"expand.cpp",ROOT/"scripts/moc_numeric_desktop.py",
                         ROOT/"scripts/moc_sleep.py",ROOT/"scripts/moc_sleep_direct.py",ROOT/"scripts/moc_sleep_dispatch.py")},
                    native_library_sha256=digest(library_path()),input_sha256=digest(HERE/"input.json"))
        write(args.output,report)
        print(json.dumps(report["summary"],indent=2),flush=True)
        if not passed: raise RuntimeError("Held-out behavioral gates failed. See saved results.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,required=True)
    p.add_argument("--output",type=Path,default=HERE/"results.json")
    p.add_argument("--blocks",type=int,default=SCALE)
    p.add_argument("--cpu",type=int)
    p.add_argument("--memory",choices=["growing","expanded","direct"])
    p.add_argument("--blob",type=Path)
    p.add_argument("--lib",type=Path)
    p.add_argument("--traced",action="store_true")
    args=p.parse_args()
    if args.cpu is not None: os.sched_setaffinity(0,{args.cpu})
    os.environ.pop("ANPM_NEXT_CONCEPT_MODEL",None)
    os.environ["ANPM_PHRASE_LEARNING"]="on"
    os.environ["ANPM_NUMERIC_BACKEND"]="auto"
    if args.memory:
        write(args.output,memory_worker(args.store,args.memory,args.blob,args.lib,args.traced))
    else:run(args)
if __name__=="__main__":
    main()
