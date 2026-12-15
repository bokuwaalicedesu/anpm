"""Pair the warmed native bypass with two ordinary public ANPM calls per identical prompt."""
from time import perf_counter_ns
from pathlib import Path
import json
import os
import subprocess
import sys

from grade import HERE,freeze,isolate

def main(study,worker=False):
    store=study/"transfer/reopened-anpm"
    directory=study/"warmed-local"
    if not worker:
        env={**os.environ,"ANPM_EVALUATOR_HOST_NET":os.readlink("/proc/self/ns/net"),"ANPM_ROUTER_TEACHING":"off","ANPM_AUTO_SLEEP":"off"}
        subprocess.run(["unshare","-Urn","--",sys.executable,"-B",__file__,str(study),"--worker"],env=env,check=True)
        return
    from moc_client import ask_moc,TEACHER_BLOCKED
    from study import write
    net,attempts=isolate()
    from moc_admission import ram_admission_store
    memory=ram_admission_store(store)
    token=TEACHER_BLOCKED.set(True)
    result=[]
    try:
        for case in freeze()["eligible"]:
            for name in ("prime","timed"):
                start=perf_counter_ns()
                run=ask_moc(case["prompt"],admissions_path=memory,save=False)
                elapsed=(perf_counter_ns()-start)/1e6
                graph=run.get("portable_composition",{})
                outputs=graph.get("outputs",{})
                correct=(run.get("route")=="moc" and outputs.get("tax_cents")==case["tax_cents"] and outputs.get("total_cents")==case["total_cents"] and graph.get("teacher_calls")==0)
                row=dict(id=case["id"],condition=name,public_ms=elapsed,correct=correct,receipt=graph,public_answer=run.get("answer"),network=net)
                write(directory/(case["id"]+"-"+name+".json"),row)
                if name=="timed": result.append(row)
                if not correct or attempts:raise AssertionError((case["id"],run.get("reason"),attempts))
    finally:TEACHER_BLOCKED.reset(token)
    write(directory/"scores.json",result)
if __name__=="__main__":
    main(Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HERE,"--worker" in sys.argv)
