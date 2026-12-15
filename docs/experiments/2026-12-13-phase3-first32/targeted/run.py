"""Teacher-connected acquisition and network-isolated evaluation of two public definitions."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from time import perf_counter, sleep

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_explanation_memory import catalog, DIRECTORY
from moc_ram_guard import require_headroom
from moc_router_cycle import drain, FOLDER

PERSONAL=Path.home()/".local/state/anpm/pathways"
CACHE=Path.home()/".cache/anpm/study/phase3-first32/targeted"
def read(p):
    return json.loads(p.read_bytes())

def save(name,data):
    save_report(HERE/name,data)

def inputs():
    for name,digest in read(HERE/"freeze.json")["sha256"].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError("Frozen control inputs changed")
    return read(HERE/"selection.json"),read(HERE/"panel.json")

def graph(store):
    rows=catalog(store)
    files=sorted((Path(store.path)/DIRECTORY).rglob("*"))
    state=Path(store.path)/DIRECTORY/"state.bin"
    return {"topics":{e["topic"]:{"nodes":len(e["clauses"]),"edges":len(e["edges"])} for e in rows},
            "state_bytes":state.stat().st_size if state.exists() else 0,
            "state_sha256":hashlib.sha256(state.read_bytes()).hexdigest() if state.exists() else None,
            "files_bytes":sum(p.stat().st_size for p in files if p.is_file()),
            "apm_count":len(list(Path(store.path).glob("*.apm")))}

def compact(run):
    return {"route":run.get("route"),"answer":run.get("answer"),"elapsed_ms":run.get("elapsed_ms"),
            "request_id":run.get("id"),"admission":run.get("admission"),"reason":run.get("reason"),
            "concept":run.get("concept_explanation"),"positions":[run.get("prompt_rows"),run.get("decode_rows")],
            "provider":(run.get("native") or {}).get("teacher_provider"),"qualifications":run.get("qualification"),
            "teacher_calls":run.get("foreground_teacher_calls"),"feedback":run.get("router_feedback"),
            "trace":[[s["name"],s["status"]] for s in run.get("stages",[])]}

def offline(arm,source):
    cases,panel=inputs()
    if os.readlink("/proc/self/ns/net")==os.environ.get("HOST_NS"):
        raise RuntimeError("Network namespace unchanged")
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1",18769))==0:
            raise RuntimeError("Teacher is reachable")
    if [x["ifname"] for x in json.loads(subprocess.check_output(["ip","-j","link"]))] != ["lo"]:
        raise RuntimeError("Evaluation retained an outside interface")
    contacts=[]
    def guard(event,args):
        if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
            contacts.append(str(args[1]))
            raise RuntimeError("Offline evaluator attempted transport")
    sys.addaudithook(guard)
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    with tempfile.TemporaryDirectory() as tmp:
        copy=Path(tmp)/"pathways"
        shutil.copytree(source,copy)
        store=ram_admission_store(copy)
        token=TEACHER_BLOCKED.set(True)
        try:
            matrix={}
            for c in cases:
                matrix[c["id"]]=[]
                for p in panel[c["id"]]:
                    run=ask_moc(p["prompt"],admissions_path=store,grounded=True,
                                conversation=InventoryConversation(),save=False)
                    entry=compact(run)
                    entry["answered"]=bool(run.get("route")=="moc" and (run.get("answer") or "").strip())
                    if entry["answered"]:
                        if (run.get("prompt_rows") or 0)+(run.get("decode_rows") or 0)!=0:
                            raise ValueError("Claimed local answer had teacher positions")
                    matrix[c["id"]].append(entry)
        finally:
            TEACHER_BLOCKED.reset(token)
    if contacts: raise RuntimeError(contacts)
    save(arm+".json",{"network":os.readlink("/proc/self/ns/net"),"contacts":contacts,"cases":matrix})

def teach():
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        raise RuntimeError("Require the RAM supervisor")
    cases,_=inputs()
    os.environ.update(ANPM_TEACHER_ADAPTER="native",ANPM_NATIVE_URL="http://127.0.0.1:18769",
                      ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    store=ram_admission_store(PERSONAL)
    out=HERE/"learning.json"
    state=read(out) if out.exists() else {"before":graph(store),"rows":[],"reviews":[]}
    save("learning.json",state)
    for c in cases[len(state["rows"]):]:
        require_headroom()
        original=graph(store)
        if c["graph_id"] in original["topics"]:
            raise RuntimeError("Candidate definition pre-existed")
        run=ask_moc(c["lesson"],admissions_path=store,grounded=True,save=False,conversation=InventoryConversation())
        state["rows"].append({"id":c["id"],"before":original,"after":graph(store),"result":compact(run)})
        save("learning.json",state)
        print(c["id"],run.get("route"),run.get("admission"), flush=True)
    # The durable scheduler owns all ordinary follow-on facets. Wait for foreground
    # reviews already claimed by a desktop or advance a normal bounded batch.
    while list((PERSONAL/FOLDER/"pending").glob("*.json")):
        require_headroom()
        start=perf_counter()
        result=drain(store)
        if result["decision"]=="busy":
            sleep(1)
            continue
        state["reviews"].append({"wall_ms":(perf_counter()-start)*1000,"report":result})
        save("learning.json",state)
        if result.get("failed") or result["decision"]!="finished":
            raise RuntimeError(str(result))
    state["after"]=graph(store)
    save("learning.json",state)

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("arm",choices=("before","after","train"));ap.add_argument("--store",type=Path,default=PERSONAL);ap.add_argument("--isolated",action="store_true")
    args=ap.parse_args()
    if args.arm=="train": teach()
    elif args.isolated: offline(args.arm,args.store)
    else: subprocess.run(["unshare","-Urn","--",sys.executable,__file__,args.arm,"--isolated","--store",str(args.store)],check=True,env={**os.environ,"HOST_NS":os.readlink("/proc/self/ns/net")})
