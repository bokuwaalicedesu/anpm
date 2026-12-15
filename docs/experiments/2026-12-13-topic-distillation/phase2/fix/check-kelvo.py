"""Grade the original purchase panel on the revised verifier and prove a durable personal import."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]/"2026-12-13-example-induction"
sys.path.insert(0,str(BASE))
from acquire import api,save,serving
from grade import isolation,public_info,service,timing,verify_composition,ordinary_deferral
from snapshot import PERSONAL,inventory
from moc_goods_apps import identifier

KEY="inkling-topic-kelvo-initial"
ROWS=json.loads((HERE.parent/"protocol.json").read_bytes())["evaluation"]


def verify(which):
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED,ask_moc
    store = HERE/"after-store" if which=="case-study" else PERSONAL
    rows=list(ROWS)
    if which=="personal":
        rows.append(dict(id="PERSONAL",prompt="How much do 12 kelvos cost at $1.09 per item?",items=62,cents=6758))
    namespace=isolation()
    with service(store) as port:
        connections=[]
        def audit(event,args):
            if event=="socket.connect" and args[1]!=("127.0.0.1",port):
                connections.append(str(args[1]))
                raise RuntimeError("Model disconnected")
        sys.addaudithook(audit)
        flag=TEACHER_BLOCKED.set(True)
        done=[]
        try:
            ram=ram_admission_store(store)
            for case in rows:
                prompt=case["prompt"]
                public,elapsed=timing(lambda:public_info(ask_moc(prompt,admissions_path=ram,save=False)))
                http,h_elapsed=timing(lambda:api(f"http://127.0.0.1:{port}/v1","/ask",{"prompt":prompt}))
                if "cents" in case:
                    expected=dict(items=case["items"],total_cents=case["cents"])
                    ok=all(verify_composition(a,expected,identifier("math")) for a in (public["discovery"] or {},http)) and public["route"]=="moc" and public["prompt_positions"]==public["decode_positions"]==0
                else:
                    ok=ordinary_deferral(public) and http["status"]=="deferred"
                done.append(dict(case=case,expected_met=ok,http=http,http_ms=h_elapsed,desktop=public,desktop_ms=elapsed))
        finally:
            TEACHER_BLOCKED.reset(flag)
    save(HERE/(which+"-kelvo.json"),dict(rows=done,namespace=namespace,outbound_model_contacts=connections))
    if not all(x["expected_met"] for x in done) or connections:
        raise RuntimeError("Inspect panel failure")
    print(which,len(done),"passed; zero model contacts")


def promote():
    panel=json.loads((HERE/"case-study-kelvo.json").read_bytes())
    if not all(r["expected_met"] for r in panel["rows"]) or panel["outbound_model_contacts"]:
        raise RuntimeError("Qualification failed")
    packet=json.loads((HERE/(KEY+"-packet.json")).read_bytes())
    old=inventory(PERSONAL)
    with serving(PERSONAL,True) as url:
        result=api(url,"/discover/import",packet)
        retry=api(url,"/discover/import",packet)
    new=inventory(PERSONAL)
    added={k:v for k,v in new.items() if k not in old}
    retained=all(new.get(k)==v for k,v in old.items())
    save(HERE/"personal-promotion.json",dict(before=len(old),after=len(new),old_checkpoints_unchanged=retained,added=added,
         result=result,identical_retry=retry==result,source_sha256=packet["sha256"]))
    if not retained or retry!=result or result["status"]!="admitted":
        raise RuntimeError("Unexpected promotion state")
    print("Persistent installation",len(old),len(new),added)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("stage",choices=("case-study","personal","promote"));p.add_argument("--worker",action="store_true");a=p.parse_args()
    if a.stage=="promote": promote()
    elif a.worker: verify(a.stage)
    else:
        env=dict(os.environ,ANPM_EVALUATION_HOST_NET=os.readlink("/proc/self/ns/net"),ANPM_TEACHER_ADAPTER="disconnected",
                 ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off",ANPM_TOPIC_TEACHING="off")
        subprocess.run(["unshare","-Urn","--",sys.executable,"-B",__file__,a.stage,"--worker"],env=env,check=True)
