"""Grade a different teacher scene with explicit pixel ownership and a teacher-blocked edited image."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import numpy as np
from generate import render_file
from moc_admission import ram_admission_store
from moc_router_cycle import _read,_save
from scene_revision import load_parent
from scene_program import emit_scene, material_meshes

HERE=Path(__file__).resolve().parent
p=HERE/"revised-personal"
base=p/"transfer-source"
changed=p/"after/changed-scene"
grade_path=HERE.parents[1]/"2026-12-13-conversational-recolor/grade.py"
spec=importlib.util.spec_from_file_location("masked_grade",grade_path)
grade=importlib.util.module_from_spec(spec)
spec.loader.exec_module(grade)
store=ram_admission_store()
rev,program,values=load_parent(base,"frozen-third-scene",store,1024,768)
result=_read(changed/"inference.json")
endpoint=result["scene_edit"]
worker=_read(p/"worker.json")
assert rev["graph_id"] not in [worker['parent_graph'],worker['child_graph']]
assert endpoint["rule"]==worker["rules"][0]["key"]
source=emit_scene(program,values)
assert source.count("return {scene:")==1
key=source.split("return {scene:")[1].split(",")[0]
mesh=endpoint["mesh_id"]
sphere,=[m for m in material_meshes(program) if m["object"]=="sphere"]
code=f"""{key}.fog=null;
 {key}.background=new THREE.Color(0);
 {key}.traverse(o => {{ if(o.isMesh) o.material=new THREE.MeshBasicMaterial({{color:0}}); }});
 n{mesh}.material=new THREE.MeshBasicMaterial({{color:0x00ff00}});
 n{sphere['mesh_id']}.material=new THREE.MeshBasicMaterial({{color:0xff0000}});
 return {{scene:"""
mask=p/"transfer-mask-checked"
mask.mkdir(exist_ok=True)
module=source.replace("return {scene:",code)
if (mask/"scene.png").is_file():
    assert (mask/"scene.mjs").read_text()==module
else:
    (mask/"scene.mjs").write_text(module)
    render_file(mask/"scene.mjs",mask,1024,768,"software")
old,new,labels=[grade.pixels(t/"scene.png") for t in (base,changed,mask)]
ring=labels[:,:,1]>0
ball=(labels[:,:,0]>0)&~ring
delta=np.any(old!=new,axis=2)
out=dict(work_id=worker["id"],rule=endpoint["rule"],frozen_graph=rev["graph_id"],prompt=(changed/"prompt.txt").read_text(),
         route=result["route"],teacher_positions=result["prompt_positions"]+result["decode_positions"],
         changed_inside=int((delta&ring).sum()),changed_outside=int((delta&~ring).sum()),protected_pixels=int((~ring).sum()),
         protected_sphere=int(ball.sum()),sphere_changed=int((delta&ball).sum()),mask_pixels=int(ring.sum()),
         before_sha256=sha256((base/"scene.png").read_bytes()).hexdigest(),
         after_sha256=sha256((changed/"scene.png").read_bytes()).hexdigest(), backend="software, 1024 × 768")
out["passed"]=out["changed_inside"]>1000 and out["changed_outside"]==0 and out["teacher_positions"]==0 and out["protected_sphere"]>1000
_save(HERE/"transfer.json",out)
print(out)
assert out["passed"]
