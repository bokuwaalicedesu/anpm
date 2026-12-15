"""Disconnected transfer check. Evaluates immutable snapshots and writes compact public route receipts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
sys.path.insert(0,str(HERE.parents[1]/"2026-12-13-example-induction"))
from inkling import save_report

FROZEN="12f457e2e26115210c5d73c8eae950550f907329501bbe5317d8059ce56d3135"

def evaluate(path, output):
    from moc_client import ask_moc, TEACHER_BLOCKED
    from moc_admission import ram_admission_store
    from moc_conversation import InventoryConversation
    from grade import isolation
    namespace=isolation()
    contacts=[]
    def audit(kind, args):
        if kind=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
            contacts.append(str(args[1]))
            raise RuntimeError("No requests to a teacher are allowed")
    sys.addaudithook(audit)
    data=(HERE/"transfer-frozen.json").read_bytes()
    if sha256(data).hexdigest()!=FROZEN:
        raise RuntimeError("Transfer panel has changed")
    receipts=[]
    with TemporaryDirectory() as temp:
        clone=Path(temp)/"pathways"
        shutil.copytree(path,clone)
        store=ram_admission_store(clone)
        token=TEACHER_BLOCKED.set(True)
        try:
            for case in json.loads(data):
                tic=perf_counter_ns()
                run=ask_moc(case["prompt"],admissions_path=store,grounded=True,
                            conversation=InventoryConversation(),save=False)
                ms=(perf_counter_ns()-tic)/1e6
                blocked=any("teacher is disabled" in str(s.get("details",{}).get("error","")).lower()
                            for s in run.get("stages",[]))
                route="ANPM only" if run["route"]=="moc" else (
                    "Offline deferral" if run["route"]=="error" and blocked else "Execution error")
                receipts.append({"id":case["id"],"control":case["control"],"route":route,"ms":ms,
                                 "answer":run.get("answer"),"reason":run.get("reason")})
        finally:
            TEACHER_BLOCKED.reset(token)
    save_report(output,dict(frozen_sha256=FROZEN,namespace=namespace,attempted_connections=contacts,rows=receipts))
    if contacts or any(r["route"]=="Execution error" for r in receipts):
        raise RuntimeError("Isolated evaluation had an operational error")

if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("store",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--worker",action="store_true")
    args=parser.parse_args()
    if args.worker:
        evaluate(args.store,args.output)
    else:
        env=dict(os.environ,ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off",
                 ANPM_TOPIC_TEACHING="off",ANPM_TEACHER_ADAPTER="disconnected",
                 ANPM_EVALUATION_HOST_NET=os.readlink("/proc/self/ns/net"))
        subprocess.run(["unshare","-Urn","--",sys.executable,"-B",__file__,
                        str(args.store),str(args.output),"--worker"],env=env,check=True)
