"""Recheck withheld lessons from unchanged teacher receipts via the ordinary local HTTP endpoint."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]/"2026-12-13-example-induction"
sys.path.insert(0,str(BASE))
from acquire import api,save
from grade import service,isolation
from moc_induced_teaching import FOLDER
from moc_goods_apps import identifier

KELVO="inkling-topic-kelvo-initial"
FRESH="kelvo-repair-fresh-transfer"
CONDITIONAL="kelvo-repair-conditional-control"


def immutable_inputs(store,key):
    job=store/FOLDER/"jobs"/key
    return {p.name:sha256(p.read_bytes()).hexdigest() for p in job.glob("*.json")
            if p.stem in ("request","demonstrations","challenges","source-audit") or p.stem.endswith("-query")}


def offline():
    dest=HERE/"after-store"
    ns=isolation()
    with service(dest) as port:
        url=f"http://127.0.0.1:{port}/v1"
        bad=[]
        def monitor(event,args):
            if event=="socket.connect" and args[1]!=("127.0.0.1",port):
                bad.append(str(args[1]))
                raise RuntimeError("External connection forbidden during evidence replay")
        sys.addaudithook(monitor)
        samples={}
        for key in (KELVO,FRESH,CONDITIONAL):
            job=dest/FOLDER/"jobs"/key
            files=immutable_inputs(dest,key)
            original=json.loads((job/"result.json").read_bytes())
            lesson=json.loads((job/"request.json").read_bytes())["lesson"]
            q=dict(lesson_id=key,lesson=lesson)
            start=perf_counter()
            result=api(url,"/discover",q)
            elapsed=perf_counter()-start
            retry=api(url,"/discover",q)
            assert files==immutable_inputs(dest,key) and result==retry
            samples[key]=dict(before=original,after=result,recheck_ms=1000*elapsed,unchanged_inputs=files,
                              identical_retry=True)
        save(HERE/"offline-requalification.json",dict(lessons=samples,namespace=ns,outbound_model_contacts=bad))
        if bad or samples[KELVO]["after"]["status"]!="admitted" or samples[FRESH]["after"]["status"]!="admitted" or samples[CONDITIONAL]["after"]["status"]!="withheld":
            raise RuntimeError("Review admission results before promotion")
        for key in (KELVO,FRESH):
            packet=api(url,"/discover/"+key+"/evidence")
            save(HERE/(key+"-packet.json"),packet)
    print({k:v["after"]["status"] for k,v in samples.items()})

if __name__=="__main__":
    if "--worker" in sys.argv:
        offline()
    else:
        target=HERE/"after-store"
        if not target.exists():
            shutil.copytree(HERE/"before-store",target)
        job=FOLDER+"/jobs/"+KELVO
        if not (target/job).exists():
            shutil.copytree(HERE.parent/"pilot-store"/job,target/job)
        env=dict(os.environ,ANPM_EVALUATION_HOST_NET=os.readlink("/proc/self/ns/net"),ANPM_AUTO_SLEEP="off",
                 ANPM_ROUTER_TEACHING="off",ANPM_TOPIC_TEACHING="off",ANPM_TEACHER_ADAPTER="disconnected")
        subprocess.run(["unshare","-Urn","--",sys.executable,"-B",__file__,"--worker"],env=env,check=True)
