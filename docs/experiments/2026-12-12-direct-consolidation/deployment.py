"""Measure the actual selected generation under a public request lease in a disposable store."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import study
from moc_sleep_generation import benchmark_workspace, head, stage_benchmark, source_identity

def gate(source,report,output):
    primary=json.loads(report.read_text())
    s=primary["summary"]
    digest=sha256(report.read_bytes()).hexdigest()
    rows={c["id"]:c for c in primary["candidates"]}
    control=rows["growing"]
    candidate=rows[s["winner"]]
    decision=dict(primary_report_sha256=digest,fixture=False,eligible=False,publication_qualification=None,
                  selected_shadow=s["winner"],source=source_identity(source),personal_published=False,profiles={})
    if candidate["arm"]!="direct" or s["checks_passed"]!=s["checks_total"]:
        decision["description"]="The current store stays active. No direct layout passed all primary gates."
        study.write(output,decision);return
    with benchmark_workspace(prefix="anpm-lease-gate-") as tmp,study.guarded_training() as guard:
        tmp=Path(tmp);path=tmp/"copied";shutil.copytree(source,path)
        roots,groups,layouts=study.build_images(path,tmp)
        blob=layouts[candidate["layout"]]["path"].read_bytes()
        h=sha256(blob).hexdigest()
        assert decision["source"]==source_identity(path)
        q=dict(source=decision["source"],arena_sha256=h,heldout_cases=s["checks_total"],heldout_passed=s["checks_passed"],
               regressions=0,baseline_resident_bytes=control["accounted_resident_bytes"],
               candidate_resident_bytes=candidate["accounted_resident_bytes"],candidate_p95_us=candidate["public_p95_us"],
               limit_p95_us=s["p95_limit_us"],primary_sha256=digest,release_checkpointed=False,
               purpose="Isolated activation after measured unleased primary qualification")
        generation=stage_benchmark(path,blob,source=q["source"],expected_head=head(path),qualification={**q, "fixture":"isolated historical deployment measurement"})
        assert head(path)["active"]==generation
        decision.update(generation=generation,selected_arena_sha256=h,isolated_qualification=q)
        approvals={}
        for mode in ("growing","leased","switch"):decision["profiles"][mode]=[]
        # Interleave separate interpreter measurements to limit time-dependent host effects.
        for i in range(4):
            for mode in (("growing","leased") if i%2==0 else ("leased","growing")):
                guard.check()
                cmd=[sys.executable,str(study.HERE/"serving-worker.py"),"--store",str(path),"--mode",mode]
                if i==0:cmd.append("--checks")
                if i==3:cmd.append("--traced")
                result=subprocess.run(cmd,check=True,capture_output=True,text=True,env=dict(os.environ,PYTHONHASHSEED="37"))
                decision["profiles"][mode].append(json.loads(result.stdout))
        result=subprocess.run([sys.executable,str(study.HERE/"serving-worker.py"),"--store",str(path),"--mode","switch","--checks"],
            capture_output=True,text=True,check=True,env=dict(os.environ,PYTHONHASHSEED="37"))
        decision["profiles"]["switch"].append(json.loads(result.stdout))
        # Keep a portable, checksum-verifiable copy of the measured layout.
        layout_file=output.parent/"selected-arena.bin"
        layout_file.write_bytes(blob)
        decision["arena_file"]=layout_file.name
        for mode in ("growing","leased"):
            rows=decision["profiles"][mode]
            untraced=[r for r in rows if not r["traced"]]
            t=next(r for r in rows if r["traced"])
            approvals[mode]=dict(public_p95_us=median(r["public_p95_us"] for r in untraced),
                public_p50_us=median(r["public_p50_us"] for r in untraced),heap_delta=t["heap_delta"],
                native_bytes=t["native_bytes"],accounted_resident_bytes=t["native_bytes"]+t["heap_delta"],
                pss_bounds=[min(r["pss_delta"] for r in untraced),max(r["pss_delta"] for r in untraced)],
                median_rss_growth=median(r["rss_delta"] for r in untraced))
        old,new=approvals["growing"],approvals["leased"]
        limit=min(s["p95_limit_us"],old["public_p95_us"]*(1+primary["protocol"]["tolerance"]))
        outcomes=[decision["profiles"][m][0]["cases"] for m in ("growing","leased","switch")]
        gates=dict(behavior=all(o==outcomes[0] for o in outcomes),
            source_stable=source_identity(path)==q["source"],
            resident_memory=new["accounted_resident_bytes"]<old["accounted_resident_bytes"],
            physical_memory=new["pss_bounds"][1]+4096<=old["pss_bounds"][0],
            tail_latency=new["public_p95_us"]<=limit)
        decision.update(measured=approvals,gates=gates,p95_limit_us=limit,tested_on="Disposable exact copy of the WSL store")
        decision["eligible"]=all(gates.values())
        failed=[k.replace("_"," ") for k,v in gates.items() if not v]
        if decision["eligible"]:
            decision["publication_qualification"]={**q,"purpose":"Measured public generation with reader lease",
                "heldout_cases":q["heldout_cases"]+len(outcomes[0]),"heldout_passed":q["heldout_passed"]+len(outcomes[0]),
                "candidate_p95_us":new["public_p95_us"],"limit_p95_us":limit,
                "baseline_resident_bytes":old["accounted_resident_bytes"],"candidate_resident_bytes":new["accounted_resident_bytes"]}
            decision["description"]="The direct generation passed the memory, public latency and behavior gates on the isolated store."
        else:
            decision["description"]="Keep the current ANPM. The direct generation preserved the tested behavior but failed the "+", ".join(failed)+" gate"+("s." if len(failed)!=1 else ".")
        study.write(output,decision)
        print(json.dumps({k:decision[k] for k in ("description","gates","measured","p95_limit_us")},indent=2))
if __name__=="__main__":
    p=ArgumentParser(description=__doc__);p.add_argument("--store",type=Path,required=True)
    p.add_argument("--primary",type=Path,default=study.HERE/"results.json")
    p.add_argument("--output",type=Path,default=study.HERE/"decision.json")
    p.add_argument("--cpu",type=int,default=2)
    a=p.parse_args();os.sched_setaffinity(0,{a.cpu})
    if a.output.resolve().is_relative_to(a.store.resolve()):p.error("Write the decision outside the store")
    gate(a.store,a.primary,a.output)
