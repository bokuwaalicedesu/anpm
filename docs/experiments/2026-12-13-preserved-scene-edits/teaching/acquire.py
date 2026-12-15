"""Actual desktop public route on the two historical development parents and personal store."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from time import monotonic,sleep

from generate import run_scene
from moc_admission import ram_admission_store
from moc_router_cycle import FOLDER, _check_ram, _load_bank

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]/"2026-12-13-ring-color-followup/independent/after"
STORE=Path.home()/".local/state/anpm/pathways"
OUT=HERE/sys.argv[1]
OUT.mkdir(exist_ok=False)
CHECK=ram_admission_store(STORE)
shutil.copyfile(STORE/FOLDER/"model.bin",OUT/"before-model.bin")
assert all(r.get("family")!="scene.preserve-color.v1" for r in _load_bank(STORE)["rules"])
prompt="Make the ring navy. Leave the sphere just as it is."
ids=[]
for i in range(2):
    root=BASE/str(i)/"parent"
    seal=json.loads((root/"inference.json").read_text())["scene_revision"]
    args=dict(store=STORE, parent_run=root, conversation_id=seal["conversation_id"])
    _check_ram(10)
    before=run_scene(prompt,"anpm-only",OUT/("before-"+str(i)),1024,768,**args)
    result=run_scene(prompt,"anpm-enabled",OUT/("teacher-"+str(i)),1024,768,**args)
    print(i,before["route"],result["route"],result.get("reason"),result.get("router_feedback"),flush=True)
    if result.get("router_feedback",{}).get("id"):
        ids.append(result["router_feedback"]["id"])
for i,work in enumerate(ids):
    done=STORE/FOLDER/"done"/(work+".json")
    end=monotonic()+300
    while not done.is_file() and monotonic()<end:
        _check_ram(10)
        sleep(.6)
    if not done.is_file():
        raise SystemExit("no durable decision for "+work)
    shutil.copyfile(done,OUT/("decision-"+str(i)+".json"))
    decision=json.loads(done.read_text())
    print(work,decision['decision'],decision.get('votes'),flush=True)
shutil.copyfile(STORE/FOLDER/"model.bin",OUT/"after-model.bin")
