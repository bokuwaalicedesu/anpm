import sys, json, hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[4]/'research/scene-renderer'))
from scene_program import compile_scene,inspect_scene,UnsupportedScene
rows={}
def check(k,v):
    try:
        g=compile_scene(v); d=inspect_scene(g); rows[k]=dict(packed_bytes=len(g),nodes=len(d['nodes']),edges=len(d['edges']),sha256=hashlib.sha256(g).hexdigest(),positions=[n['inputs'][1:] for n in d['nodes'] if n['primitive']=='position.set'])
        if k.startswith('island'): rows[k].pop('positions')
    except (UnsupportedScene,ValueError) as e: rows[k]=dict(reason=str(e))
for f in sorted(HERE.glob('island-*/scene.mjs')): check(f.parent.name,f.read_text())
for k,v in json.loads((HERE/'freeze.json').read_bytes())['cases'].items():check(k,v)
with (HERE/sys.argv[1]).open('x') as fp: json.dump(rows,fp,indent=2)
print({k:r.get('reason','compiled') for k,r in rows.items()})
