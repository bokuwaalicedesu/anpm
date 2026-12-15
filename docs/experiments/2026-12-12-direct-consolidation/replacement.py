"""Measure optional retirement of durable duplicate programs in an isolated store."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from shutil import copytree
from statistics import median
import sys
import tempfile
from unittest.mock import patch
import study
from moc_sleep_generation import source_identity

def trial(source):
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0)) if 2 not in os.sched_getaffinity(0) else 2})
    with tempfile.TemporaryDirectory(prefix="anpm-replacement-") as tmp, study.guarded_training() as guard:
        tmp=Path(tmp)
        path=tmp/"store";copytree(source,path)
        identity=source_identity(path)
        roots,groups,layouts=study.build_images(path,tmp)
        arms={"growing":study.RamAdmissions(path)}
        released={"growing":0}
        for name in ("local","nested_percentage_amount+rate_fraction"):
            blob=layouts[name]["path"].read_bytes()
            view=study.DirectStore(path,blob)
            released[name]=view.release_covered(blob)
            arms[name]=view
        prompts=[" || ".join(q) for q in study.WORKLOAD]
        samples={name:[] for name in arms}
        ref=[study.signature(study.public(arms["growing"],p)) for p in prompts]
        rng=Random(43988)
        with patch("moc_client.native_control",side_effect=AssertionError("Unexpected teacher on local arithmetic")):
            for v in arms.values():
                assert [study.signature(study.public(v,p)) for p in prompts]==ref
            for i in range(32):
                order=[(k,p) for k in arms for p in prompts]
                rng.shuffle(order)
                for name,p in order:
                    samples[name].append(study.timed(arms[name],p))
                if i%8==0: guard.check()
        rows={}
        for name,v in arms.items():
            s=v.measure()
            native=study.resident_stats(v) or {}
            image=v.image.stats() if name!="growing" else {}
            rows[name]=dict(records_released=released[name],resident_records=s["resident_records"],
                canonical_resident_bytes=s["resident_bytes"],native_cache_capacity=native.get("arena_reserved",0)+native.get("plan_reserved",0),
                image_allocated=image.get("usable_bytes",0), image_wrapper=image.get("python_owned_bytes",0),
                scratch_bytes=image.get("scratch_bytes"),public_p50_us=median(samples[name]),public_p95_us=study.tail(samples[name]),
                records_on_ssd=s["checkpoint_records"],checkpoint_bytes=s["checkpoint_bytes"],
                native_teacher_positions=0,public_us=samples[name])
        assert source_identity(path)==identity
        return dict(arms=rows,source=identity,answers=[r["answers"] for r in ref],
                    caveat="Matched shadow calls; sum of owned program/cache components excludes other Python objects, process overhead and generation leases.")
if __name__=="__main__":
    parser=ArgumentParser();parser.add_argument("--store",type=Path,required=True);parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args();result=trial(args.store);study.write(args.output,result)
    for name,r in result["arms"].items(): print(name,r["records_released"],r["resident_records"],r["public_p95_us"])
