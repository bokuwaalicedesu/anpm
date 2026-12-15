"""Run two matched passes in each mode. Report the second without dropping the first receipt."""
import argparse
import json
from pathlib import Path
from time import perf_counter
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/"research/scene-renderer"))
from generate import run_scene

if __name__ == '__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--store',type=Path,required=True)
    args=ap.parse_args()
    args.out.mkdir(exist_ok=False,parents=True)
    prompt=json.loads((HERE/'panel.json').read_text())['cases'][0]['prompt']
    rows=[]
    for i in range(2):
        for mode in ('inkling-only','anpm-only'):
            folder=args.out/(str(i+1)+'-'+mode)
            started=perf_counter()
            gen=run_scene(prompt,mode,folder,1024,768,'software',
                          store=args.store if mode=='anpm-only' else None,max_tokens=1728)
            wall=(perf_counter()-started)*1000
            report=json.loads((folder/'renderer.json').read_text())
            row={"role":"warm-up" if i==0 else "measured","mode":mode,"actual_route":gen['route'],"wall_ms":wall,
                 "generation_ms":gen['wall_ms'],"isolated_render_ms":report['sandbox']['wall_ms'],
                 "prompt_positions":gen['prompt_positions'],"decode_positions":gen['decode_positions'],
                 "prompt_cache_tokens":(gen.get('engine_timings') or {}).get('cache_n'),"backend":report['backend']}
            rows.append(row)
            (args.out/'timings.json').write_text(json.dumps(rows,indent=2)+'\n')
            assert (folder/'scene.png').read_bytes()==(HERE/'runs/cold/scene.png').read_bytes()
            print(row, flush=True)
