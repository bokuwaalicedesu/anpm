"""Render mesh IDs independently of paint and check contextual routing on nearby requests."""
from hashlib import sha256
from importlib.util import spec_from_file_location, module_from_spec
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from generate import run_scene, render_file
from moc_admission import ram_admission_store
from moc_ram import encode
from scene_pathways import records

from check import FAILED, HERE, PARENT, STATE, report


def colors(path):
    spec=spec_from_file_location("read_renderer_pixels",HERE.parent/"2026-12-13-conversational-recolor/grade.py")
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.pixels(path)


def render_mask():
    before=PARENT
    after=HERE/"after/blue"
    scene=json.loads((before/"inference.json").read_bytes())["scene"]
    port=next(x for x in scene["ports"] if x["geometry"]=="TorusGeometry")
    sphere=next(x for x in scene["ports"] if x["geometry"]=="SphereGeometry")
    code=(before/"scene.mjs").read_text()
    assert code.count("return {scene:")==1
    variable=code.split("return {scene:")[1].split(",")[0]
    injection=f"""{variable}.fog = null;
  {variable}.background = new THREE.Color(0);
  {variable}.traverse(o => {{ if(o.isMesh) o.material = new THREE.MeshBasicMaterial({{color:0}}); }});
  n{port['mesh_id']}.material = new THREE.MeshBasicMaterial({{color:0x00ff00}});
  n{sphere['mesh_id']}.material = new THREE.MeshBasicMaterial({{color:0xff0000}});
  return {{scene:"""
    directory=HERE/"mask"
    directory.mkdir(exist_ok=True)
    (directory/"scene.mjs").write_text(code.replace("return {scene:",injection))
    render_file(directory/"scene.mjs",directory,1024,768,"software")
    a,b,mask=(colors(x/"scene.png") for x in (before,after,directory))
    changed=np.any(a!=b,axis=2)
    ring=mask[:,:,1]>0
    ball=(mask[:,:,0]>0)&~ring
    report(HERE,"pixels.json",dict(width=1024,height=768,mask="Independent flat mesh-ID render with the original camera and occlusion",
        ring_mesh=port["mesh_id"],ring_material=port["material_id"],sphere_mesh=sphere["mesh_id"],
        changed_all=int(changed.sum()),visible_ring_pixels=int(ring.sum()),changed_inside_ring=int(np.sum(changed&ring)),
        protected_pixels=int(np.sum(~ring)),changed_outside_ring=int(np.sum(changed&~ring)),
        sphere_excluding_mixed_boundary=int(ball.sum()),changed_on_sphere=int(np.sum(changed&ball)),
        parent_png=sha256((before/"scene.png").read_bytes()).hexdigest(),
        after_png=sha256((after/"scene.png").read_bytes()).hexdigest()))
    assert changed.sum()>10000 and (changed&~ring).sum()==0 and ball.sum()>1000


def controls():
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off")
    failed=json.loads((FAILED/"inference.json").read_bytes())
    prompt=(FAILED/"prompt.txt").read_text()
    chat=failed["scene_revision"]["conversation_id"]
    table=[
        ("different-chat",prompt,"separate-conversation",1024),
        ("new-composition",prompt.replace("a studio","a new studio"),chat,1024),
        ("changed-placement",prompt.replace("to its right","to its left"),chat,1024),
        ("changed-shape",prompt.replace("upright blue ring","upright blue cylinder"),chat,1024),
        ("changed-viewpoint",prompt.replace("at a slight angle","from overhead"),chat,1024),
        ("negated-color",prompt.replace("upright blue ring","upright ring that is not blue"),chat,1024),
        ("conditional-color",prompt+" Make the ring blue only if the sphere is red.",chat,1024),
        ("changed-canvas",prompt,chat,800),
        ("two-color-changes",prompt.replace("smaller red sphere","smaller green sphere"),chat,1024),
        ("new-color",prompt.replace("upright blue ring","upright teal ring"),chat,1024),
        ("repeat",prompt,chat,1024),
    ]
    with TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/"snapshot"
        shutil.copytree(STATE,snapshot)
        relevant=set(failed["scene"]["prior_scene_ids"])
        for k,ctx,*_ in list(records(ram_admission_store(snapshot))):
            if k not in relevant:
                (snapshot/(sha256(encode(ctx)).hexdigest()+".apm")).unlink()
        s=Path(tmp)/"active"
        snapshot.rename(s)
        results=[]
        with patch("moc_client.native_control",side_effect=AssertionError("Unexpected teacher event")):
            for name,q,c,w in table:
                previous=HERE/"after/blue" if name=="repeat" else PARENT
                r=run_scene(q,"anpm-only",Path(tmp)/name,w,768,store=s,parent_run=previous,conversation_id=c,source_only=True)
                evidence=r.get("scene",{}).get("binding_evidence") or {}
                hit=evidence.get("kind")=="conversation_material_template"
                results.append(dict(name=name,prompt=q,canvas=[w,768],same_chat=c==chat,
                                    uses_parent=hit,route=r["route"],reason=r.get("reason"),evidence=evidence))
                assert hit==(name in ("new-color","repeat")),name
                if name=="repeat": assert evidence["changed_ports"]==[]
        report(HERE,"controls.json",results)


if __name__=="__main__":
    render_mask()
    controls()
