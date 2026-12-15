"""Check the same public boundary panel on each native desktop snapshot, with no external network."""
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
from time import perf_counter
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/"scripts"))
from moc_admission import ram_admission_store
from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation
if os.readlink("/proc/self/ns/net") == os.environ["PARENT_NET"]:
    raise RuntimeError("Isolate the network before measuring routes")
store=ram_admission_store(Path(sys.argv[1]))
TEACHER_BLOCKED.set(True)
os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off")
contacts=[]
def audit(event, args):
    if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
        contacts.append(str(args[1]))
        raise RuntimeError("Attempted teacher connection")
sys.addaudithook(audit)
out=[]
panel=(here/"panel.json").read_bytes()
for row in json.loads(panel):
    ti=perf_counter()
    run=ask_moc(row["prompt"],grounded=True,conversation=InventoryConversation(),admissions_path=store,save=False)
    ms=(perf_counter()-ti)*1000
    status="local" if run["route"]=="moc" else "defer" if any("teacher is disabled" in str(s.get("details",{}).get("error","")).lower() for s in run["stages"]) else "error"
    passed=(row["expected"]=="defer" and status=="defer") or (status=="local" and run["answer"]==row["expected"])
    out.append(dict(**row,status=status,answer=run["answer"],passed=passed,ms=ms))
Path(sys.argv[2]).write_text(json.dumps(dict(panel_sha256=hashlib.sha256(panel).hexdigest(),rows=out,contacts=contacts),indent=2)+"\n")
for x in out:
    if not x["passed"]:print(x["description"],x["status"],x["answer"])
