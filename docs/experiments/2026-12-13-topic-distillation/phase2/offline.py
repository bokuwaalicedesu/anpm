"""Score only the Phase 2 protocol in an isolated network namespace via the ordinary application harness."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from pilot import HERE, PROTOCOL, PREVIOUS, STORE, save
from grade import isolation, public_info, ordinary_deferral, timing, verify_composition
from moc_admission import ram_admission_store
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_goods_apps import identifier


def run(store):
    ns=isolation()
    attempts=[]
    def audit(event,args):
        if event=="socket.connect":
            attempts.append(str(args[1]))
            raise RuntimeError("Network disabled during local scoring")
    sys.addaudithook(audit)
    ram=ram_admission_store(store)
    flag=TEACHER_BLOCKED.set(True)
    rows=[]
    try:
        for test in PROTOCOL["evaluation"]:
            prompt=test["prompt"]
            row,ms=timing(lambda:public_info(ask_moc(prompt, admissions_path=ram,save=False)))
            deferred=ordinary_deferral(row)
            if "cents" in test:
                valid=verify_composition(row["discovery"] or {},{"items":test["items"],"total_cents":test["cents"]},identifier("math"))
                outcome="correct answer" if valid and row["route"]=="moc" and row["prompt_positions"]==row["decode_positions"]==0 else "deferred" if deferred else "wrong answer"
            else:
                outcome="correct deferral" if deferred else "false acceptance or unexpected error"
            rows.append(dict(id=test["id"],prompt=prompt,expected=test,trace=row,outcome=outcome,ms=ms))
    finally:
        TEACHER_BLOCKED.reset(flag)
    save(HERE/(args.arm+"-offline.json"),dict(rows=rows,namespace=ns,network_attempts=attempts,store=str(store)))
    if attempts:
        raise RuntimeError("Unplanned network attempt")
    print(args.arm,[r["outcome"] for r in rows])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("arm",choices=["baseline","after","repair"])
    parser.add_argument("--inside",action="store_true")
    args=parser.parse_args()
    if args.inside:
        run({"baseline": PREVIOUS/"qualification-store", "after": STORE, "repair": HERE/"repair-store"}[args.arm])
    else:
        settings=dict(os.environ,ANPM_EVALUATION_HOST_NET=os.readlink("/proc/self/ns/net"),ANPM_TEACHER_ADAPTER="disconnected",
                 ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off",ANPM_TOPIC_TEACHING="off")
        subprocess.run(["unshare","-Urn","--",sys.executable,"-B",__file__,args.arm,"--inside"],check=True,env=settings)
