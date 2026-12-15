"""Run held-out examples against real localhost HTTP and the desktop function in a private netns."""
import argparse
from contextlib import contextmanager
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from threading import Thread
from time import perf_counter_ns
from urllib.request import ProxyHandler, Request, build_opener

from snapshot import HERE,dump
DIGEST={"main":"23d825c63e5484ccd86aa6b0a049d713bfa70f6f2aa04bb1a4db5c8576899113",
        "independent":"a62472cfc014924047355ad81b0d6051f5aad31f301c30022de0bd0dfa9132fc",
        "repair":"3160080ddf3882b818d1f62e1bdd0fb0ba53f8da83cc5d6faca9a77cce27f62d",
        "replication":"28afcb84e4cd90112cd4d51659cac40223a6950dc536223b70b958f6a313d348"}
QUANTITY_DIGEST="642b6f95ce0ceb62808f7bfb58532f89a93276eddcdd075fd4be523c7cee5285"

def panel(corpus):
    folder=HERE/corpus if corpus in ("independent","replication") else HERE
    data=(folder/("repair-reserve.json" if corpus=="repair" else "panel.json")).read_bytes()
    assert sha256(data).hexdigest()==DIGEST[corpus]
    frozen=json.loads(data)
    wording=(HERE/"quantity-prompts.json").read_bytes()
    assert sha256(wording).hexdigest()==QUANTITY_DIGEST
    phrases=json.loads(wording)["tessel" if corpus=="main" else "independent"]
    for row in frozen["supported"]:
        assert row['total_cents']==row['price_cents']*row['items']
    return frozen,[] if corpus in ("repair","replication") else phrases


@contextmanager
def service(path):
    from moc_portable_server import create_server
    srv=create_server(path,port=0)
    thread=Thread(target=srv.serve_forever,daemon=True)
    thread.start()
    try:yield srv.server_port
    finally:
        srv.shutdown()
        thread.join()
        srv.server_close()


def isolation():
    before=os.environ["ANPM_EVALUATION_HOST_NET"]
    worker=os.readlink("/proc/self/ns/net")
    if before==worker:raise RuntimeError("New network namespace required")
    subprocess.run(["ip","link","set","lo","up"],check=True)
    denied={}
    for port in (18769,18870):
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            code=sock.connect_ex(("127.0.0.1",port))
            if code==0:raise RuntimeError("A teacher port is reachable.")
            denied[port]=os.strerror(code)
    return dict(evaluation=worker,host=before,teacher_connect_results=denied)


def timing(function):
    t=perf_counter_ns();res=function();return res,(perf_counter_ns()-t)/1_000_000


def public_info(row):
    candidate=next((v for v in row.values() if isinstance(v,dict) and "pathways" in v and "outputs" in v),None)
    return dict(route=row.get("route"),answer=row.get("answer"),reason=row.get("reason"),
                prompt_positions=row.get("prompt_rows"),decode_positions=row.get("decode_rows"),
                discovery=candidate,stages=row.get("stages",[]),foreground_teacher_calls=row.get("foreground_teacher_calls",[]))


def ordinary_deferral(row):
    return row["route"]=="error" and any("teacher is disabled" in str(s.get("details",{}).get("error","")).lower() for s in row["stages"])


def currency_numbers(answer):
    return [int(Decimal(x)*100) for x in re.findall(r"\$\s*(\d+(?:\.\d{2})?)(?!\d|\.\d)",answer or "")]


def verify_composition(payload,example,math_id,quantity_only=False):
    paths=payload.get("pathways") or []
    outputs=payload.get("outputs") or {}
    if payload.get("status")!="answered" or payload.get("teacher_calls")!=0 or outputs.get("quantity")!=example["items"]:
        return False
    if quantity_only:
        return len(paths)==1 and paths[0].get("graph_id") not in (None,math_id)
    edges=payload.get("connections") or []
    if len(paths)!=2 or paths[0].get("graph_id") in (None,math_id) or paths[1].get("graph_id")!=math_id:return False
    if outputs.get("subtotal_cents")!=example["total_cents"] or example["total_cents"] not in currency_numbers(payload.get("answer")):return False
    return any(e.get("from")==paths[0]["graph_id"] and e.get("to")==math_id and e.get("port")=="quantity" and e.get("value")==example["items"] for e in edges)


def worker(name,store_dir,out,corpus,quantity_only,has_conversion,has_price):
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED,ask_moc
    from moc_goods_apps import identifier
    namespace=isolation()
    teacher_attempts=[]
    allowed_http=[]
    anonymous=build_opener(ProxyHandler({}))
    frozen,phrases=panel(corpus)
    store=ram_admission_store(store_dir)
    rows=[]
    def check(prompt,port,case,kind):
        def http_call():
            request=Request(f"http://127.0.0.1:{port}/v1/ask",method="POST",headers={"Content-Type":"application/json"},data=json.dumps(dict(prompt=prompt)).encode())
            with anonymous.open(request,timeout=15) as response:
                assert response.status==200
                return json.load(response)
        api,api_ms=timing(http_call)
        public,public_ms=timing(lambda:public_info(ask_moc(prompt,admissions_path=store,save=False)))
        api_deferred=api.get("status")=="deferred"
        public_deferred=ordinary_deferral(public)
        expected=(kind=="quantity" and has_conversion) or (kind=="supported" and has_conversion and has_price)
        if expected:
            valid=verify_composition(api,case,identifier("math"),kind=="quantity")
            p=public["discovery"] or {}
            # The public receipt must expose the same executed pathways, intermediate and answer.
            complete=(valid and public["route"]=="moc" and public["answer"]==api["answer"]
                      and p.get("outputs")==api.get("outputs") and p.get("pathways")==api.get("pathways")
                      and public["prompt_positions"]==0 and public["decode_positions"]==0)
            outcome="correct local answer" if complete else "deferred" if api_deferred and public_deferred else "other or incorrect answer"
        else:
            complete=api_deferred and public_deferred
            outcome="correct deferral" if complete else "other local answer" if public.get("answer") and api_deferred else "incorrect acceptance or failure"
        rows.append(dict(id=case["id"],class_name=case.get("class"),kind=kind,prompt=prompt,oracle=case,expected="answer" if expected else "defer",
                    verified=bool(complete),outcome=outcome,api_ms=api_ms,public_ms=public_ms,http=api,public=public))

    with service(store_dir) as port:
        def audit(event,args):
            if event!="socket.connect" or args[0].family not in (socket.AF_INET,socket.AF_INET6):return
            address=args[1]
            if address!=("127.0.0.1",port):
                teacher_attempts.append(str(address));raise RuntimeError("Only the scoring API can be reached.")
            allowed_http.append(address[1])
        sys.addaudithook(audit)
        token=TEACHER_BLOCKED.set(True)
        try:
            if not quantity_only:
                for group in ("supported","controls"):
                    for case in frozen[group]: check(case["prompt"],port,case,group)
            for i,(case,prompt) in enumerate(zip(frozen["independent_unit_examples"] if phrases else [],phrases,strict=True),1):
                obj=dict(id="Q"+str(i),packs=case["sleeves"],items=case["loose_items"])
                check(prompt,port,obj,"quantity")
        finally:TEACHER_BLOCKED.reset(token)
    numerical=[]
    if has_conversion:
        from moc_induced_teaching import active_records
        from moc_induced_program import evaluate, describe
        # Choose the learned record by its identified alias, independently of the text parser.
        expected_alias={"independent":"glintroll","replication":"lunet"}.get(corpus,"tessel")
        candidates=[record for record in active_records(store) if expected_alias in record["aliases"]]
        if len(candidates)==1:
            selected=candidates[0]
            for case in frozen["independent_unit_examples"]:
                try:
                    value=evaluate(selected["program"],case["sleeves"])
                    numerical.append(dict(input=case["sleeves"],observed=value,expected=case["loose_items"],
                        correct=value==case["loose_items"],program=selected["program"].hex(),rule=describe(selected["program"]),graph_id=selected["id"]))
                except ValueError as exc:
                    numerical.append(dict(input=case["sleeves"],expected=case["loose_items"],correct=False,reason=str(exc)))
    assert not teacher_attempts and len(allowed_http)==len(rows)
    dump(out,dict(arm=name,study_set=corpus,panel_sha256=DIGEST[corpus],namespace=namespace,store=str(store_dir),
           model_socket_attempts=teacher_attempts,api_connections=len(allowed_http),numeric_induction=numerical,results=rows,results_count=len(rows),
           checks_passed=sum(r["verified"] for r in rows)))
    print(name,corpus,sum(r["verified"] for r in rows),"/",len(rows),flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser();cli.add_argument("name");cli.add_argument("store",type=Path);cli.add_argument("out",type=Path)
    cli.add_argument("--corpus",choices=("main","independent","repair","replication"),default="main")
    cli.add_argument("--has-conversion",action="store_true");cli.add_argument("--has-price",action="store_true")
    cli.add_argument("--quantity-only",action="store_true");cli.add_argument("--worker",action="store_true");a=cli.parse_args()
    if a.worker:
        worker(a.name,a.store.resolve(),a.out,a.corpus,a.quantity_only,a.has_conversion,a.has_price)
    else:
        env={**os.environ,"ANPM_EVALUATION_HOST_NET":os.readlink("/proc/self/ns/net"),"ANPM_AUTO_SLEEP":"off",
             "ANPM_ROUTER_TEACHING":"off","ANPM_TEACHER_ADAPTER":"disconnected","ANPM_TOPIC_TEACHING":"off"}
        subprocess.run(["unshare","-Urn","--",sys.executable,"-B",__file__,*sys.argv[1:],"--worker"],env=env,check=True)
