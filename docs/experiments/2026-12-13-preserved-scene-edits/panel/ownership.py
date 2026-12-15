"""Diagnostic single-mesh ownership checks on minimally changed synthetic programs."""
from pathlib import Path
import json
from scene_edit_feedback import _owned
from scene_revision import _graph
from scene_program import compile_scene,emit_scene,material_meshes
from moc_admission import ram_admission_store

HERE=Path(__file__).resolve().parent
parent=HERE/'initial/original/after/0/parent'
receipt=json.loads((parent/'inference.json').read_bytes())
store=ram_admission_store(Path.home()/'.local/state/anpm/pathways')
desc,approved=_graph(store,receipt['scene']['graph_id'])
source=emit_scene(approved)
original=material_meshes(approved)
torus,=[m for m in original if m['geometry']=='TorusGeometry']
sphere,=[m for m in original if m['geometry']=='SphereGeometry']
floor,=[m for m in original if m['geometry']=='PlaneGeometry']

def alias(owner,mat):
    # Change only the material consumed by this mesh. Keep the archived descriptor,
    # proving that it cannot grant paint access after mesh material ownership changes.
    old='const n'+str(owner['mesh_id'])+'=new THREE.Mesh('
    command,=[s.strip() for s in source.splitlines() if s.strip().startswith(old)]
    new=command.replace(',n'+str(owner['material_id'])+');',',n'+str(mat['material_id'])+');')
    assert new!=command and source.count(command)==1
    return compile_scene(source.replace(command,new))

def extra_owner(owner):
    # Append a reachable extra mesh after the producer. The original program
    # retains the same topological ordering and the original ports keep their IDs.
    extras=f"const additionalMesh=new THREE.Mesh(n8,n{owner['material_id']}); n0.add(additionalMesh); "
    return compile_scene(source.replace('return {scene:',extras+'return {scene:'))

def check(port,program,role):
    use=_owned(desc,program,role,port['geometry'])
    return use is not None
rows=[]
for name,data,expect in (
        ('unchanged original',approved,(True,True)),
        ('protected sphere consumes ring paint',alias(sphere,torus),(False,False)),
        ('additional floor consumes protected sphere paint',extra_owner(sphere),(True,False))):
    result=(check(torus,data,'ring'),check(sphere,data,'sphere'))
    rows.append(dict(case=name,expected=list(expect),observed=list(result),passed=result==expect))
assert all(r['passed'] for r in rows),rows
(HERE/'ownership.json').write_text(json.dumps(dict(source_graph=receipt['scene']['graph_id'],
  scope='Direct ownership verifier diagnostic on in-memory fixtures. No modified graph was admitted or rendered.',results=rows),indent=2)+'\n')
print(rows)
