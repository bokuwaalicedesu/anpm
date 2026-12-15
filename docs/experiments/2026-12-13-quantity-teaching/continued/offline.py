"""Score continued-training prompts and fresh variants in a network namespace."""
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_admission import ram_admission_store

if os.readlink("/proc/self/ns/net")==os.environ["PARENT_NET"]:
    raise RuntimeError("Use an isolated network namespace.")
os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
contacts=[]
def audit(event, args):
    if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
        contacts.append(str(args[1]))
        raise RuntimeError("Network attempt during disconnected testing")
sys.addaudithook(audit)
TEACHER_BLOCKED.set(True)
with TemporaryDirectory() as folder:
    store=ram_admission_store(shutil.copytree(Path(sys.argv[1]),Path(folder)/"store"))
    probes=json.loads((HERE/"panel.json").read_bytes())
    batch=Path.home()/".local/share/anpm/corpora/phase3-v1/batches/training-00041-00048.json"
    originals=[dict(ordinal=n,prompt=r["prompt"]) for n,r in enumerate(json.loads(batch.read_bytes())["examples"],41)]
    records=[]
    for group,panel in (("fresh",probes),("original",originals)):
        for row in panel:
            tic=perf_counter()
            r=ask_moc(row["prompt"],grounded=True,conversation=InventoryConversation(),save=False,admissions_path=store)
            elapsed=(perf_counter()-tic)*1000
            deferred=any("teacher is disabled" in str(s.get("details",{}).get("error","")).lower() for s in r.get("stages",[]))
            status="local" if r["route"]=="moc" else "deferred" if deferred else "error"
            records.append(dict(group=group,ordinal=row["ordinal"],prompt=row["prompt"],status=status,
                                answer=r.get("answer"),reason=r.get("reason"),ms=elapsed))
save_report(Path(sys.argv[2]), dict(rows=records,contacts=contacts))
if contacts or any(r["status"]=="error" for r in records):
    sys.exit(1)
