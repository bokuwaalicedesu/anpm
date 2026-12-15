"""Independently grade the admitted property port and the complete output image."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from acquire import HERE, STORE
from generate import render_file
from moc_admission import ram_admission_store
from scene_program import emit_scene, material_meshes
from scene_revision import _graph


def read(path):
    return json.loads(path.read_bytes())


def rgba(path):
    root=HERE.parents[3]
    raw=subprocess.check_output([str(root/"research/scene-renderer/.toolchain/node/bin/node"),
                    str(root/"docs/experiments/2026-12-12-scene-pathways/pixels.cjs"),str(path)])
    return np.frombuffer(raw,np.uint8).reshape((768,1024,4))


def grade():
    scene=HERE/"acquired"
    rev=read(scene/"inference.json")["scene_revision"]
    _,program=_graph(ram_admission_store(STORE),rev["graph_id"])
    meshes=material_meshes(program)
    sphere,=[m for m in meshes if m["geometry"]=="SphereGeometry"]
    ring,=[m for m in meshes if m["geometry"]=="TorusGeometry"]
    canonical=emit_scene(program,{row["material_id"]:row["rgb"] for row in rev["overrides"]})
    assert canonical.count("return {scene:")==1
    scene_name=canonical.split("return {scene:")[1].split(",")[0]
    # Preserve all transforms, occlusion, depth testing and coverage. Replace only mask materials.
    injected=f"""{scene_name}.fog=null;
  {scene_name}.background=new THREE.Color(0);
  {scene_name}.traverse(o=>{{if(o.isMesh)o.material=new THREE.MeshBasicMaterial({{color:0}});}});
  n{sphere['mesh_id']}.material=new THREE.MeshBasicMaterial({{color:0x00ff00}});
  n{ring['mesh_id']}.material=new THREE.MeshBasicMaterial({{color:0xff0000}});
  return {{scene:"""
    mask=HERE/"target-mask"
    mask.mkdir(exist_ok=True)
    source=canonical.replace("return {scene:",injected)
    if not (mask/"scene.png").exists():
        (mask/"scene.mjs").write_text(source)
        render_file(mask/"scene.mjs",mask,1024,768,"software")
    else:
        assert source==(mask/"scene.mjs").read_text()
    ids=rgba(mask/"scene.png")
    target=ids[:,:,1]>0
    protected_ring=(ids[:,:,0]>0)&~target
    parent=rgba(scene/"scene.png")
    rows=[]
    for folder in ("before","before-two-authorizations","before-with-role-swap","after","without-sphere","without-preservation"):
        arm=HERE/folder
        if not (arm/"results.json").exists(): continue
        result=read(arm/"results.json")
        for case in result["outcomes"]:
            if not case["generated"]: continue
            kid=case["revision"]
            output=rgba(arm/case["id"]/"scene.png")
            changes=np.any(parent!=output,axis=2)
            ports={p["material_id"]:p["rgb"] for p in kid["overrides"]}
            prior={p["material_id"]:p["rgb"] for p in rev["overrides"]}
            desired={"sphere-2":0x800080,"role-swap":0xfa8072}.get(case["id"],0x008080)
            changed_inputs=[mid for mid in set(ports)|set(prior) if ports.get(mid)!=prior.get(mid)]
            row=dict(arm=folder,case=case["id"],prompt=case["prompt"],rule=case["endpoint"].get("rule"),
                 preservation=case["endpoint"].get("preservation"),same_graph=kid["graph_id"]==rev["graph_id"],
                 same_parent=kid["parent"]==rev["revision_id"],desired_rgb=desired,effective_rgb=ports.get(sphere["material_id"]),
                 target_material=sphere["material_id"],target_mesh=sphere["mesh_id"],changed_inputs=changed_inputs,
                 render_ms=read(arm/case["id"]/"renderer.json")["timing_ms"]["total"],
                 target_pixels=int(target.sum()),changed_sphere=int((changes&target).sum()),
                 protected_pixels=int((~target).sum()),changed_outside_sphere=int((changes&~target).sum()),
                 ring_pixels_without_mixed_edges=int(protected_ring.sum()),changed_ring=int((changes&protected_ring).sum()),
                 teacher_positions=case["positions"],sha256=sha256((arm/case["id"]/"scene.png").read_bytes()).hexdigest())
            row["passed"]=bool(row["same_graph"] and row["same_parent"] and changed_inputs==[sphere["material_id"]]
                               and desired==row["effective_rgb"] and row["teacher_positions"]==0
                               and row["changed_sphere"]>1000 and row["changed_outside_sphere"]==0
                               and row["ring_pixels_without_mixed_edges"]>1000)
            if case["kind"] in ("swap","preserve"):
                edge=row["preservation"] or {}
                row["passed"] = row["passed"] and bool(edge.get("rule")) and edge.get("protected_target")=="ring" and (
                    edge.get("protected_mesh_id"),edge.get("protected_material_id"))==(ring["mesh_id"],ring["material_id"])
            rows.append(row)
    (HERE/"pixel-grades.json").write_text(json.dumps(rows,indent=2,ensure_ascii=False)+"\n")
    assert all(r["passed"] for r in rows)
    print("Pixel-graded renders",len(rows),"; visible sphere",target.sum(),"; protected", (~target).sum())
if __name__=="__main__": grade()
