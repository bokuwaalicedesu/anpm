"""Freeze the original desktop evidence, parameter intervention and bounded-language controls."""
from pathlib import Path
import json, hashlib, shutil, sys
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
raw=Path.home()/'.local/state/anpm/experiments/scene-images'
rows=[]
ids=['20261213-210042-b3rulw8m','20261213-210229-dhjrk0xg','20261213-210438-qtiasj9b']
for i,name in enumerate(ids):
    dst=HERE/('island-'+str(i+1));dst.mkdir()
    a=raw/name/'assets'
    for file in ('scene.mjs','scene.png','renderer.json','inference.json','learning.json','prompt.txt'):
        shutil.copyfile(a/file,dst/file)
    rows.append(dict(id=name,sha256=hashlib.sha256((dst/'scene.mjs').read_bytes()).hexdigest(),decision=json.loads((dst/'learning.json').read_bytes())))
body="""const rows = [[1,2,3],[4,5,6]];
rows.forEach(([x,y,z], i) => {
 const cube = new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial({color:0xfab177}));
 cube.position.set(x,y,z+i); scene.add(cube);
});
"""
module='export function createScene(THREE) { const scene = new THREE.Scene(); const camera = new THREE.PerspectiveCamera(45,1,0.1,100); %s return {scene,camera}; }'
controls={
   'positive':body,
   'changed-position':body.replace('4,5,6','7,2,5'),
   'row-too-short':body.replace('4,5,6','4,5'),
   'nested-nonnumeric':body.replace('4,5,6','4,{s:5},6'),
   'whole-array-callback':body.replace('z], i)', 'z], i, all)'),
   'callback-return':body.replace('scene.add(cube);','return cube;'),
   'excessive-geometry':body.replace('BoxGeometry()','BoxGeometry(1,1,1,999999)'),
   'random-coordinate':body.replace('z+i','Math.random()'),
}
frozen=dict(created=datetime.now(timezone.utc).isoformat(),records=rows,cases={k:module%v for k,v in controls.items()},changed_original={'source':'island-2','field':'keep roof material','from_hex':'0x3f6f5a','to_hex':'0xae3153','assert':'changed RGB affects pixels, independent recompiled and directly rendered source match'})
(HERE/'freeze.json').write_text(json.dumps(frozen,indent=2)+'\n')
