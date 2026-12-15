"""Compile the two archived teacher scenes into the growing store after independent validation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'research/scene-renderer'))
from scene_contract import LEGACY_CONTRACT as CONTRACT
from generate import module_text, render_file, qualify, write_json
from moc_admission import ram_admission_store

def observe(folder, target, store, journal):
    receipt = json.loads((folder / 'inference.json').read_text())
    prompt = (folder / 'prompt.txt').read_text()
    src = (folder / 'scene.mjs').read_text()
    width, height = receipt['width'], receipt['height']
    request = f"{CONTRACT}\nFrame: {width} × {height} pixels.\nScene request:\n{prompt}"
    if (folder / 'request.txt').read_text() != request or sha256(request.encode()).hexdigest() != receipt['request_sha256']:
        raise ValueError("Archived input does not match the rendering contract")
    rid = receipt['teacher_request_id']
    with journal.open('rb') as stream:
        events = [json.loads(line) for line in stream if rid.encode() in line]
    tokens = [e['piece'] for e in events if e.get('kind') == 'token']
    finishes = [e for e in events if e.get('kind') == 'finish']
    if len(finishes) != 1 or finishes[0]['reason'] != 'eos' or finishes[0]['route'] != 'inkling':
        raise ValueError("Missing complete Inkling event stream")
    if not tokens or tokens[-2:] != ['<|end_message|>', '<|content_model_end_sampling|>']:
        raise ValueError("Unexpected native response boundaries")
    core = ''.join(tokens[:-2])
    witness = module_text((folder / 'answer.txt').read_text())[0]
    if core.strip() != src.strip() or witness != src or sha256(src.encode()).hexdigest() != receipt['module_sha256']:
        raise ValueError("Native execution, archived answer and source differ")
    target.mkdir(parents=True, exist_ok=False)
    (target / 'scene.mjs').write_text(src)
    report = render_file(target / 'scene.mjs', target, width, height, 'software')
    if (target / 'scene.png').read_bytes() != (folder / 'scene.png').read_bytes():
        raise ValueError("Historical teacher PNG did not reproduce")
    out = qualify(prompt,target,store,receipt,report,'software')
    if out['decision'] != 'admitted':
        raise ValueError(out)
    write_json(target/'source.json', {"request_id": rid, "source_folder": folder.name,
               "token_events":len(tokens), "original_prompt_rows":receipt['prompt_positions'],
               "original_decode_rows":receipt['decode_positions'], "new_teacher_positions":0})
    print(folder.name, out["graph_id"],out["nodes"],out["edges"],out["packed_bytes"],flush=True)

if __name__ == '__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--store',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    store=ram_admission_store(args.store)
    for identifier, prefix in (('studio','studio-anpm-enabled'),('lighthouse','island-1728-anpm-enabled')):
        observe(HERE.parent/'2026-12-12-scene-rendering'/prefix, args.out/identifier, store,
                Path.home()/'.local/state/anpm/native-events.jsonl')
