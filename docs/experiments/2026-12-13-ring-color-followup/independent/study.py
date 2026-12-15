"""Independent, teacher-blocked reserve. Every edit starts from its own sealed parent."""
import argparse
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
from moc_router_cycle import _unpack
from scene_edit_learning import _rows, _lineage
from scene_revision import _graph, seal
from scene_program import emit_scene

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
PERSONAL=Path.home()/'.local/state/anpm/pathways'
ASSETS=Path.home()/'.local/state/anpm/experiments/scene-images'
BANK=Path('router-teaching-v1/model.bin')
CSS={'pink':0xffc0cb,'olive':0x808000,'#33ccee':0x33ccee,'navy':0x000080}
PANEL=HERE/'panel.json'
assert sha256(PANEL.read_bytes()).hexdigest()==(HERE/'panel.sha256').read_text().split()[0]
panel=json.loads(PANEL.read_bytes())
spec=spec_from_file_location('pixel_reader',HERE.parents[1]/'2026-12-13-conversational-recolor/grade.py')
pixels=module_from_spec(spec)
spec.loader.exec_module(pixels)


def write(file,data):
    file.write_text(json.dumps(data,indent=2)+'\n')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def prepare(directory,store,id,chat):
    original=ASSETS/id/'assets'
    scene=directory/'parent'
    scene.mkdir()
    for name in ('scene.mjs','scene.png','prompt.txt'):
        shutil.copyfile(original/name,scene/name)
    past=json.loads((original/'inference.json').read_bytes())
    gid=past['scene']['graph_id']
    _,program=_graph(store,gid)
    overrides={o['material_id']:o['rgb'] for o in past['scene']['overrides']}
    assert emit_scene(program,overrides)==(scene/'scene.mjs').read_text()
    assert digest(scene/'scene.mjs')==past['module_sha256']
    seal(store,scene,past,chat)
    write(scene/'inference.json',past)
    rows=_rows(program)
    torus,=[p for p in rows if p['geometry']=='TorusGeometry']
    sphere,=[p for p in rows if p['geometry']=='SphereGeometry']
    assert sum(p['material_id']==torus['material_id'] for p in rows)==1
    # Isolate visible mesh IDs using the recorded camera, occlusion and AA.
    mask=directory/'mask'
    mask.mkdir()
    original=(scene/'scene.mjs').read_text()
    anchor='return {scene:'
    assert original.count(anchor)==1
    var=original.split(anchor)[1].split(',')[0]
    replace=f"""{var}.fog = null;
    {var}.background = new THREE.Color(0);
    {var}.traverse(o => {{ if(o.isMesh) o.material = new THREE.MeshBasicMaterial({{color:0}}); }});
    n{torus['mesh_id']}.material = new THREE.MeshBasicMaterial({{color:0x00ff00}});
    n{sphere['mesh_id']}.material = new THREE.MeshBasicMaterial({{color:0xff0000}});
    return {{scene:"""
    (mask/'scene.mjs').write_text(original.replace(anchor,replace))
    render_file(mask/'scene.mjs',mask,1024,768,'software')
    raw_mask=pixels.pixels(mask/'scene.png')
    inside=raw_mask[:,:,1]>0
    ball=(raw_mask[:,:,0]>0)&~inside
    info=dict(graph_id=gid,source_sha256=sha256(program).hexdigest(),geometry_lineage=_lineage(rows),torus=torus,sphere=sphere,
              original_png=digest(scene/'scene.png'),revision=past['scene_revision'],inside=int(inside.sum()),protected_sphere=int(ball.sum()))
    write(directory/'source.json',info)
    assert inside.sum()>1000 and ball.sum()>1000
    return scene,past,overrides,torus,inside,ball


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['before','after','ablate'])
    parser.add_argument('--bank',type=Path)
    parser.add_argument('--source-store',type=Path,default=PERSONAL)
    opt=parser.parse_args()
    out=HERE/opt.mode
    out.mkdir()
    active=opt.bank or HERE/'bank-before/model.bin'
    assert active and active.is_file()
    shutil.copyfile(active,out/'model.bin')
    bank=_unpack((out/'model.bin').read_bytes())
    write(out/'bank.json',dict(sha256=digest(active),generation=bank['generation'],rules=bank['rules']))
    os.environ.update(ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off',ANPM_FIVE_W='off')
    results=[]
    class UnexpectedTeacher(BaseException): pass
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/'store'
        shutil.copytree(opt.source_store,path)
        # The only changed input across ablation/active is the tested bank.
        shutil.copyfile(active,path/BANK)
        store=ram_admission_store(path)
        for si,source in enumerate(panel['source_runs']):
            source_out=out/str(si)
            source_out.mkdir()
            chat='reserve-chat-'+str(si)
            parent,past,overrides,torus,mask,sphere=prepare(source_out,store,source,chat)
            before=pixels.pixels(parent/'scene.png')
            with patch('moc_client.native_control',side_effect=UnexpectedTeacher),patch('moc_router_cycle._native',side_effect=UnexpectedTeacher):
                for row in [*panel['edits'],*panel['controls']]:
                    key,prompt,*color=row
                    destination=source_out/key
                    try:
                        r=run_scene(prompt,'anpm-enabled',destination,1024,768,store=path,parent_run=parent,
                                    conversation_id=chat if key!='wrong_chat' else 'other-chat')
                    except UnexpectedTeacher:
                        results.append(dict(source=source,case=key,expected=bool(color),teacher_attempt=True,passed=False))
                        continue
                    served=r['status']=='generated'
                    summary=dict(source=source,case=key,prompt=prompt,expected=bool(color),served=served,route=r['route'],
                                 reason=r.get('reason'),wall_ms=r.get('wall_ms'),teacher_positions=r['prompt_positions']+r['decode_positions'])
                    if served:
                        after=pixels.pixels(destination/'scene.png')
                        changed=np.any(before!=after,axis=2)
                        new_overrides={p['material_id']:p['rgb'] for p in r['scene']['overrides']}
                        changed_ids=sorted(k for k in overrides.keys()|new_overrides.keys() if overrides.get(k)!=new_overrides.get(k))
                        edit=r.get('scene_edit') or {}
                        summary.update(relation=edit.get('relation'),target_material=edit.get('material_id'),
                              prior_revision_verified=edit.get('parent_revision')==past['scene_revision']['revision_id'],
                              same_graph=r['scene']['graph_id']==past['scene']['graph_id'],
                              changed_material_ids=changed_ids,changed_ring=int((changed&mask).sum()),
                              changed_off_ring=int((changed&~mask).sum()),changed_sphere=int((changed&sphere).sum()),
                              rendering_ms=json.loads((destination/'renderer.json').read_bytes())['timing_ms']['total'],
                              output_sha256=digest(destination/'scene.png'),effective_rgb=new_overrides.get(torus['material_id']))
                        summary['passed']=bool(color and summary['teacher_positions']==0 and summary['relation']=='scene.named-paint.v1'
                            and summary['prior_revision_verified'] and summary['same_graph'] and changed_ids==[torus['material_id']]
                            and summary['effective_rgb']==CSS[color[0]] and summary['changed_ring']>100 and summary['changed_off_ring']==0)
                    else:
                        summary['passed']=not color and r['status']=='deferred' and summary['teacher_positions']==0
                    results.append(summary)
                    write(out/'results.json',results)
    print(opt.mode,[(s['case'],s.get('served'),s['passed']) for s in results],flush=True)


if __name__=='__main__':
    main()
