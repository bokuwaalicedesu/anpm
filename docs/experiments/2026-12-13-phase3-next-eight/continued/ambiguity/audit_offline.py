"""Replay actual desktop routing offline; retain clock choice and clarification decisions."""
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
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_clarification import ACTIONS,percentage_observation
from moc_conversation import InventoryConversation
if os.readlink("/proc/self/ns/net")==os.environ["PARENT_NET"]:raise RuntimeError("Isolate the network")
os.environ.update(ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off", ANPM_TEACHER_ADAPTER="disconnected")
TEACHER_BLOCKED.set(True)
contacts=[]
def audit(event,args):
    if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
        contacts.append(str(args[1]))
        raise RuntimeError("No teacher connections in this audit")
sys.addaudithook(audit)
panel_path=here/(sys.argv[3] if len(sys.argv)>3 else "panel.json")
payload=panel_path.read_bytes()
if panel_path.name=="panel.json":
    assert hashlib.sha256(payload).hexdigest()==json.loads((here/"freeze.json").read_bytes())["panel_sha256"]
data=json.loads(payload)
panel=data if isinstance(data,list) else data["rows"]
store=ram_admission_store(Path(sys.argv[1]))
rows=[]
for case in panel:
    start=perf_counter()
    r=ask_moc(case["prompt"], grounded=True, conversation=InventoryConversation(), admissions_path=store, save=False,desktop_clock=case.get("reference") or case.get("instant") or case.get("desktop_clock"))
    ms=(perf_counter()-start)*1000
    native=[s for s in r['stages'] if s.get("op")=="native" or s.get("key")=="native" or s.get("details",{}).get("clock_policy")]
    status="local" if r["route"]=="moc" else "deferred" if any("teacher is disabled" in str(s.get("details",{}).get("error","")).lower() for s in r['stages']) else "error"
    rows.append(dict(id=case["id"],route=r["route"],status=status,answer=r.get("answer"),admission=r.get("admission"),
                     reference=r.get('instant'),native_details=native,negative_lesson=r.get("negative_lesson"),ms=ms))
    assert status in ("local","deferred")
out=dict(panel_sha256=hashlib.sha256(payload).hexdigest(),store=str(store.path),available_foreground_actions=list(ACTIONS),rows=rows,contacts=contacts)
(here/sys.argv[2]).write_text(json.dumps(out,indent=2)+"\n")
for r in rows:print(r["id"],r["status"],[s.get("details",{}).get("clock_policy") for s in r["native_details"]])
