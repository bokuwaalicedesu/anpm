"""One ordinary request in a new desktop profile; observe its default worker without driving it."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import os
import shutil
import socket
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]/"scripts"))
SOURCE = HERE.parent.parent/"2026-12-13-phase3-first32"/"rows"/"03.json"
PANEL = [
    ("Public changed quantities", "An entire cheesecake supplies 2,400 calories. One slice supplies 300. Nora ate three quarters of the cake. How many slices did she eat?", "6 slices"),
    ("Changed item and fraction", "A tart contains 1800 calories. Each slice contains 150 calories. Mara ate half of the tart. How many slices did Mara eat?", "6 slices"),
    ("Missing per-slice measure", "A tart contains 1800 calories. Mara ate half of the tart. How many slices did Mara eat?", None),
]


def foreground(path):
    from inkling import save_report
    from moc_admission import ram_admission_store
    from moc_client import ask_moc
    from moc_conversation import InventoryConversation
    import moc_router_cycle as cycle
    if not os.environ.get("ANPM_RAM_SUPERVISOR_PID"):
        raise RuntimeError("Use with-training-ram.py for this experiment.")
    if path.exists() and any(path.iterdir()):
        raise RuntimeError("This experiment requires a new empty profile.")
    question = json.loads(SOURCE.read_bytes())["prompt"]
    policy = cycle._policy(path)
    if policy["mode"]!="on":
        raise RuntimeError("Default automatic teaching must be enabled.")
    started=time.perf_counter()
    run=ask_moc(question,admissions_path=ram_admission_store(path),grounded=True,
                conversation=InventoryConversation(),save=False)
    answered=time.perf_counter()
    job=(run.get("router_feedback") or {}).get("id")
    basic={k:run.get(k) for k in ("id","route","reason","answer","variant","admission",
                                      "prompt_rows","decode_rows","foreground_teacher_calls","router_feedback")}
    data={"utc":datetime.now(timezone.utc).isoformat(),"store":str(path),"initial_files":0,
          "policy":policy,"source":question,"first":basic,"first_ms":(answered-started)*1000}
    dest=HERE/"auto.json"
    save_report(dest,data)
    if not job:
        raise RuntimeError("No automatic review was queued.")
    journal=path/cycle.FOLDER
    receipt_path=journal/"done"/(job+".json")
    pending=journal/"pending"
    while time.perf_counter()-answered<240 and not receipt_path.is_file():
        time.sleep(0.1)
    if not receipt_path.is_file():
        raise RuntimeError("Automatic review did not finish: "+str(cycle.status(path,job)))
    data.update(review=json.loads(receipt_path.read_bytes()),wait_to_review_ms=(time.perf_counter()-answered)*1000)
    save_report(dest,data)
    if data["review"]["decision"] not in ("admitted","verified"):
        raise RuntimeError(str(data["review"]["reason"]))
    for _ in range(1200):
        if not any(pending.glob("*.json")):
            break
        time.sleep(.1)
    if any(pending.glob("*.json")):
        raise RuntimeError("An automatic follow-up is still pending.")
    data.update(final_graphs=sorted(p.name for p in path.glob("*.apm")),
                completed_jobs=len(list((journal/"done").glob("*.json"))))
    save_report(dest,data)
    print("First",run["route"],run["answer"],"Auto review",data["review"]["decision"],"Graphs",len(data["final_graphs"]))


def offline(path, dest):
    from inkling import save_report
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED,ask_moc
    from moc_conversation import InventoryConversation
    if os.readlink("/proc/self/ns/net") == os.environ["PARENT_NET"]:
        raise RuntimeError("Expected isolated network namespace.")
    attempts=[]
    def guard(event,args):
        if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
            attempts.append(str(args[1]))
            raise RuntimeError("Unexpected teacher socket")
    sys.addaudithook(guard)
    TEACHER_BLOCKED.set(True)
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected", ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    rows=[]
    with TemporaryDirectory() as sandbox:
        copy=Path(sandbox)/"pathways"
        if path.exists():
            shutil.copytree(path,copy)
        store=ram_admission_store(copy)
        for title,prompt,expected in PANEL:
            start=time.perf_counter()
            result=ask_moc(prompt,admissions_path=store,grounded=True,conversation=InventoryConversation(),save=False)
            elapsed=(time.perf_counter()-start)*1000
            rows.append({"title":title,"prompt":prompt,"expected":expected,"route":result["route"],
                         "answer":result.get("answer"),"reason":result.get("reason"),"ms":elapsed,"stages":result["stages"],
                         "contract_id":result.get("contract_id"),"prompt_rows":result.get("prompt_rows"),"decode_rows":result.get("decode_rows")})
    save_report(dest,{"rows":rows,"socket_attempts":attempts})
    print([(r["route"],r["answer"]) for r in rows])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("train","before","after"))
    parser.add_argument("state_home",type=Path)
    opt=parser.parse_args()
    os.environ.update(XDG_STATE_HOME=str(opt.state_home),ANPM_TEACHER_ADAPTER="native",ANPM_NATIVE_URL="http://127.0.0.1:18769")
    for var in ("ANPM_ROUTER_TEACHING","ANPM_ROUTER_BATCH_SIZE","ANPM_ROUTER_MAX_WAIT_S","ANPM_CHECKPOINT_DIR"):
        os.environ.pop(var,None)
    path=opt.state_home/"anpm/pathways"
    if opt.mode=="train":
        foreground(path)
    else:
        offline(path,HERE/(opt.mode+".json"))
