"""Run the frozen independent counting panel with the production desktop router offline."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
ap = argparse.ArgumentParser()
ap.add_argument("snapshot",type=Path)
ap.add_argument("output",type=Path)
selector=ap.add_mutually_exclusive_group()
selector.add_argument("--reserve", action="store_true")
selector.add_argument("--presentation",action="store_true")
args = ap.parse_args()
PANEL = HERE/("reserve" if args.reserve else "presentation" if args.presentation else "")
if args.output.exists():
    raise SystemExit("Output already exists")
net = os.readlink("/proc/self/ns/net")
if net == os.environ["PARENT_NET"]:
    raise RuntimeError("Private network namespace required")
os.environ.update(ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off",ANPM_TEACHER_ADAPTER="disconnected")

if socket.if_nameindex() != [(1,"lo")]:
    raise RuntimeError("Only disconnected loopback permitted")
contacts = []
def audit(key, values):
    if key=="socket.connect" and values[0].family in (socket.AF_INET,socket.AF_INET6):
        contacts.append(str(values[1]))
        raise RuntimeError("Network socket unavailable in sealed test")
sys.addaudithook(audit)

from moc_admission import ram_admission_store
from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation
TEACHER_BLOCKED.set(True)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def image_summary(path):
    records = {f.name:sha(f.read_bytes()) for f in sorted(path.glob("*.apm"))}
    if not records:
        raise SystemExit("No pathways found")
    return dict(records=len(records),digest=sha(json.dumps(records,sort_keys=True).encode()))

payload = (PANEL/"panel.json").read_bytes()
digest = sha(payload)
if digest != json.loads((PANEL/"freeze.json").read_bytes())["panel_sha256"]:
    raise RuntimeError("Independent panel has changed")
rows = []
snapshot = args.snapshot.resolve(strict=True)
original_image = image_summary(snapshot)
with TemporaryDirectory() as tmp:
    copy = Path(tmp)/"pathways"
    shutil.copytree(snapshot,copy)
    os.environ["ANPM_CHECKPOINT_DIR"] = str(copy)
    store = ram_admission_store(copy)
    for case in json.loads(payload)["rows"]:
        t0 = perf_counter()
        r = ask_moc(case["prompt"],admissions_path=store,grounded=True,conversation=InventoryConversation(),save=False)
        wall_ms = (perf_counter()-t0)*1000
        stage_errors = [str(s.get("details",{}).get("error","")) for s in r["stages"]]
        offline = any("teacher is disabled" in e.lower() for e in stage_errors)
        status = "local" if r["route"]=="moc" else "deferred" if offline else "error"
        rows.append(dict(id=case["id"],group=case["group"],status=status,wall_ms=wall_ms,trace=r))
    if original_image != image_summary(copy):
        raise RuntimeError("Disconnected evaluation changed the serving image")
summary = dict(Counter(r["status"] for r in rows))
out = dict(panel_sha256=digest, snapshot=str(snapshot), serving_image=original_image, network=net,
           parent_network=os.environ["PARENT_NET"],serving_hashes={p.name:sha(p.read_bytes()) for p in (ROOT/"scripts").glob("moc_*.py")},teacher_blocked=True,contacts=contacts,statuses=summary,rows=rows)
args.output.write_text(json.dumps(out,indent=2,default=str)+"\n")
print(summary, "network contacts",len(contacts))
