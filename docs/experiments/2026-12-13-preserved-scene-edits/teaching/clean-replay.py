"""Restore only the necessary prior scene graphs and nominated bank, then reverify a genuine observation."""
import json
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import time
from unittest.mock import patch

from generate import run_scene
from moc_admission import ram_admission_store
from moc_ram import encode
from moc_router_cycle import FOLDER, _check_ram, _load_bank, _save
from scene_pathways import FOLDER as SCENES, records
import scene_preservation as ps
from scene_revision import _graph

HERE=Path(__file__).resolve().parent
source=HERE/"attempt-3"
out=HERE/sys.argv[1]
out.mkdir(exist_ok=False)
store=out/"store"
(store/SCENES).mkdir(parents=True)
(store/FOLDER).mkdir()
personal=ram_admission_store()
receipt=json.loads((source/"decision-0.json").read_text())
graph=receipt["parent_graph"]
ids={graph}
for rule in _load_bank(personal)["rules"]:
    if rule.get("key")==receipt["authorized_paint_rule"]:
        ids.update(rule["sources"])
for key,context,_,_ in records(personal):
    if key in ids:
        name=sha256(encode(context)).hexdigest()+".apm"
        shutil.copyfile(Path(personal.path)/name,store/name)
        shutil.copyfile(Path(personal.path)/SCENES/(key+".bin"),store/SCENES/(key+".bin"))
shutil.copyfile(source/"before-model.bin",store/FOLDER/"model.bin")
db=ram_admission_store(store)
parent=Path(receipt["parent_path"])
child=Path(receipt["child_path"])
assert child.parent==source
prompt=receipt["prompt"]
args=dict(parent_run=parent,conversation_id=receipt["conversation_id"],store=store,source_only=True)
def local(name):
    with patch("moc_router_cycle._watched_native",side_effect=AssertionError("teacher contacted in ANPM-only mode")):
        return run_scene(prompt,"anpm-only",out/name,1024,768,**args)
assert local('before')['status']=='deferred'
r=json.loads((child/"inference.json").read_text())
fields=("teacher_id","teacher_provider","teacher_adapter","teacher_answer","teacher_finish","prompt_positions","decode_positions","role_check")
native={key:receipt[key] for key in fields}
_,program=_graph(db,graph)
b=ps.candidate(db,graph,program,prompt)
work=ps.enqueue(db,prompt,r,native,receipt["parent_scene"]["revision"],b,parent,child)
print(work,flush=True)
complete=store/FOLDER/"done"/(work["id"]+".json")
until=time.monotonic()+300
while not complete.exists() and time.monotonic()<until:
    _check_ram(10)
    time.sleep(.8)
decision=json.loads(complete.read_text())
after=local('after')
assert after["status"]=="generated" and decision["decision"]=="verified"
_save(out/"report.json",dict(decision=decision["decision"],rule=decision["rules"][0],restored_sources=sorted(ids),
                              teacher_prompt_positions=sum(p["prompt_positions"] for p in decision["probes"]),
                              teacher_decode_positions=sum(p["decode_positions"] for p in decision["probes"]),
                              fresh_probes=[p["request_id"] for p in decision["probes"]],
                              before="deferred",after=after["route"],module_hash=after["module_sha256"],
                              equal_to_teacher_observed_child=after["module_sha256"]==r["module_sha256"]))
