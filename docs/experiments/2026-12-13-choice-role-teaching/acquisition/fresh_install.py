"""Run ordinary foreground requests and await their normal router reviews in a new WSL profile."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import sys
from tempfile import mkdtemp
import time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from moc_ram_guard import require_headroom
if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise SystemExit("Run using with-training-ram.py")
parent=Path.home()/".cache/anpm/study/automatic-role-fold"
parent.mkdir(parents=True,exist_ok=True)
out=HERE/"installation"
out.mkdir(exist_ok=True)
manifest=out/"manifest.json"
from inkling import save_report
if manifest.exists():
    root=Path(json.loads(manifest.read_bytes())["store"])
else:
    root=Path(mkdtemp(dir=parent))/"pathways"
    root.mkdir()
    save_report(manifest,{"store":str(root),"started":datetime.now(timezone.utc).isoformat(),"initial_records":len(list(root.glob("*.apm")))})
os.environ["ANPM_CHECKPOINT_DIR"]=str(root)
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
import moc_router_cycle as cycle
assert cycle._policy(root)["mode"]=="on"
base=HERE.parents[1]/"2026-12-13-phase3-next-eight/prospective"
q1=json.loads((base/"batch/row-75.json").read_bytes())["prompt"]
q2=next(row["prompt"] for row in json.loads((base/"wording-pilot/panel.json").read_bytes()) if row["id"]=="W2").strip()
mem=ram_admission_store(root)
for name,prompt in [("graph",q1),("form",q2)]:
    require_headroom()
    path=out/(name+"-source.json")
    if path.exists():
        row=json.loads(path.read_bytes())
    else:
        start=time.perf_counter()
        run=ask_moc(prompt,grounded=True,conversation=InventoryConversation(),admissions_path=mem,save=False)
        row={"prompt":prompt,"run":run,"ms":(time.perf_counter()-start)*1000}
        save_report(path,row)
    receipt=root/cycle.FOLDER/"done"/(row["run"]["router_feedback"]["id"]+".json")
    end=time.monotonic()+360
    cycle.resume(root)
    while not receipt.is_file():
        if time.monotonic()>end: raise RuntimeError("No completed worker receipt")
        require_headroom()
        time.sleep(.5)
    review=json.loads(receipt.read_bytes())
    save_report(out/(name+"-review.json"),review)
    print(name,review["decision"],review["reason"],flush=True)
