"""Measure a privately frozen wording in a separate store using the ordinary teacher cycle."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
from time import monotonic, sleep
from unittest.mock import patch

import numpy as np
from generate import run_scene
from moc_admission import ram_admission_store
from moc_ram_guard import require_headroom
from moc_router_cycle import _journal, _read, _save

here = Path(__file__).resolve().parent
old = here.parents[1]/"2026-12-13-ring-color-followup/independent"
spec = spec_from_file_location("original_grader",old/"study.py")
grader = module_from_spec(spec)
spec.loader.exec_module(grader)
args = ArgumentParser(description=__doc__)
args.add_argument("phase",choices=("baseline","teach","score"))
args.add_argument("workspace", type=Path)
args=args.parse_args()
test = json.loads((here/"frozen.json").read_bytes())
assert sha256((here/"frozen.json").read_bytes()).hexdigest()==(here/"frozen.sha256").read_text().split()[0]
out=args.workspace.resolve()
path=out/"store"
os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="on" if args.phase=="teach" else "manual",
                  ANPM_ROUTER_MAX_WAIT_S="0")
if args.phase=="baseline":
    path.mkdir(parents=True,exist_ok=False)
    for f in grader.PERSONAL.glob("*.apm"):
        shutil.copyfile(f,path/f.name)
    shutil.copytree(grader.PERSONAL/"scene-pathways-v1",path/"scene-pathways-v1")
    (path/grader.BANK).parent.mkdir()
    shutil.copyfile(here.parent/"panel/initial/model.bin",path/grader.BANK)
store=ram_admission_store(path)
parent=out/"inputs"/"parent"
chat="unseen-preservation-construction"
if args.phase=="baseline":
    parent.parent.mkdir()
    _, _, _, _, mask, sphere = grader.prepare(parent.parent,store,grader.panel["source_runs"][0],chat)
    np.savez_compressed(out/"mask.npz",inside=mask,sphere=sphere)
def execute(key,text,mode):
    require_headroom()
    dest=out/key
    obs=run_scene(text,mode,dest,1024,768,"software",path,None,False,parent_run=parent,conversation_id=chat)
    row={k:obs.get(k) for k in ("status","route","reason","wall_ms","prompt_positions","decode_positions","scene_edit","router_feedback")}
    if (dest/"scene.png").is_file():
        img=grader.pixels.pixels(dest/"scene.png")
        changed=np.any(img!=grader.pixels.pixels(parent/"scene.png"),axis=2)
        with np.load(out/"mask.npz") as masks:
            row.update(changed_inside=int((changed&masks["inside"]).sum()),changed_outside=int((changed&~masks["inside"]).sum()),
                       changed_sphere=int((changed&masks["sphere"]).sum()))
    row["prompt"]=text
    return row
if args.phase=="teach":
    event=execute("initial-encounter",test["lesson"],"anpm-enabled")
    _save(here/"lesson.json",event)
    feedback=event.get("router_feedback") or {}
    if feedback.get("id"):
        receipt=_journal(store)/"done"/(feedback["id"]+".json")
        deadline=monotonic()+220
        while not receipt.exists() and monotonic()<deadline:
            require_headroom()
            sleep(0.35)
        if not receipt.exists():
            raise TimeoutError(feedback["id"])
        _save(here/"qualification.json",_read(receipt))
    print(event["route"],feedback.get("decision"),event.get("reason"),flush=True)
else:
    rows=[]
    for i,text in enumerate([test["transfer"],*test["controls"]]):
        with patch("moc_router_cycle._native",side_effect=AssertionError("Teacher called while scoring")), patch("moc_client.native_control",side_effect=AssertionError("Teacher called while scoring")):
            rows.append(execute(f"{args.phase}-{i}",text,"anpm-only"))
    _save(here/(args.phase+".json"),rows)
    print([(r["route"],r.get("changed_outside")) for r in rows])
