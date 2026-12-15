"""Blind image-region and route grading for the conversational recolor study."""
import json
from pathlib import Path
import subprocess
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def pixels(path):
    node = ROOT/'research/scene-renderer/.toolchain/node/bin/node'
    decoder = ROOT/'docs/experiments/2026-12-12-scene-pathways/pixels.cjs'
    raw = subprocess.check_output([str(node),str(decoder),str(path)])
    return np.frombuffer(raw,np.uint8).reshape(768,1024,4)


def read(folder, name):
    return json.loads((folder/name).read_text())


def grade(run):
    panel=read(HERE,'panel.json')
    result=[]
    for case in ('red','green'):
        source=run/('teacher-'+case)
        original=pixels(source/'scene.png')
        after=pixels(run/(case+'1')/'scene.png')
        for group in ['target','protected']:
            for key,(x,y,end_x,end_y) in panel[case][group].items():
                before=original[y:end_y,x:end_x]
                final=after[y:end_y,x:end_x]
                changed=int(np.sum(np.any(before!=final,axis=2)))
                expected=(end_x-x)*(end_y-y) if group=='target' else 0
                blue=bool(np.all(final[:,:,2]>final[:,:,0]) and np.all(final[:,:,2]>final[:,:,1]))
                assert changed==expected and (group=='protected' or blue),(case,key,changed,expected)
                result.append(dict(scene=case, region=key, group=group, pixels=int(final.shape[0]*final.shape[1]),
                                   changed=changed, all_pixels_blue_dominant=blue))
        lesson=read(source,'learning.json')
        live=read(run/(case+'1'),'inference.json')
        o=live['scene_edit']
        assert live['prompt_positions']==live['decode_positions']==0
        assert lesson['scene_connection']['mesh_id']==o['mesh_id']
        org=read(run/(case+'0'),'inference.json')
        next_edit=read(run/(case+'2'),'inference.json')
        assert live['scene_revision']['parent']==org['scene_revision']['revision_id']
        assert next_edit['scene_revision']['parent']==live['scene_revision']['revision_id']
        assert lesson['original_png_sha256']==lesson['reconstructed_png_sha256']
    (run/'graded-regions.json').write_text(json.dumps(result,indent=2)+'\n')
    print(len(result),"independent regions passed")


if __name__=='__main__':
    grade(Path(sys.argv[1]))
