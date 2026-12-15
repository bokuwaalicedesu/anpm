"""Acquisition through the public image harness on a newly generated scene in an isolated store."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import shutil
import time
from unittest.mock import patch
from generate import run_scene
from moc_admission import ram_admission_store
from moc_ram import encode
from moc_router_cycle import _read, _save, _journal, _check_ram
from scene_pathways import FOLDER, records

HERE=Path(__file__).resolve().parent
plan=HERE/"prospective.json"
assert sha256(plan.read_bytes()).hexdigest()==(HERE/"prospective.sha256").read_text().split()[0]
spec=_read(plan)
parser=argparse.ArgumentParser()
parser.add_argument("out",type=Path)
args=parser.parse_args()
out=args.out
out.mkdir(exist_ok=False,parents=True)
state=Path.home()/".local/state/anpm"
first=state/"experiments/scene-images"/spec["parent"]/"assets"
chat=_read(first/"inference.json")["scene_revision"]["conversation_id"]
db=out/"pathways"
(db/FOLDER).mkdir(parents=True)
personal=ram_admission_store()
for key,ctx,_,_ in records(personal):
    name=sha256(encode(ctx)).hexdigest()+".apm"
    shutil.copy2(Path(personal.path)/name,db/name)
    shutil.copy2(Path(personal.path)/FOLDER/(key+".bin"),db/FOLDER/(key+".bin"))
with patch("moc_client.native_control",side_effect=AssertionError("A local control called the teacher")):
    before=run_scene(spec["followup"],"anpm-only",out/"before",1024,768,store=db,parent_run=first,conversation_id=chat)
    assert before["status"]=="deferred"
_check_ram(10)
r=run_scene(spec["new_prompt"],"anpm-enabled",out/"fallback",1024,768,store=db,parent_run=first,conversation_id=chat)
print(r.get("status"),r.get("route"),r.get("router_feedback"),flush=True)
if r.get("router_feedback",{}).get("id"):
    work=r["router_feedback"]["id"]
    done=_journal(ram_admission_store(db))/"done"/(work+".json")
    until=time.monotonic()+300
    while not done.is_file() and time.monotonic()<until:
        _check_ram(10)
        time.sleep(.8)
    assert done.is_file(),work
    receipt=_read(done)
    _save(out/"worker.json",receipt)
    print(receipt["decision"],receipt.get("reason"),receipt.get("votes"),flush=True)
with patch("moc_client.native_control",side_effect=AssertionError("A local follow-up called the teacher")):
    after=run_scene(spec["followup"],"anpm-enabled",out/"after",1024,768,store=db,parent_run=first,conversation_id=chat)
_save(out/"outcome.json",dict(original_id=r.get("teacher_request_id"),before=before['route'],after=after['route'],
                              endpoint=after.get("scene_edit"),positions=after.get("prompt_positions",0)+after.get("decode_positions",0)))
