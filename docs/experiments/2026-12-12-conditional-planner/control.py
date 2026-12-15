"""Prime Inkling-only on the same photo and prompt, then score the second bypass."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT/"scripts"))
from moc_client import native_control
from moc_grounded_vision import read_ocr
from moc_ram_guard import guarded_training

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    panel = json.loads((HERE/'panel.json').read_text())
    trial = panel['cases'][0]
    image = ROOT/trial['image']
    original = sha256(image.read_bytes()).hexdigest()
    assert panel['fixtures'][trial['image']] == original
    rows = []
    with guarded_training() as guard:
        for scored in (False,True):
            guard.check()
            start = perf_counter_ns()
            observations = read_ocr(image)
            evidence = {'attachment':image.name, 'OCR from the attached PNG':[
                {'text':line.text,'bounds':[line.left,line.top,line.right,line.bottom]} for line in observations]}
            ocr_ms = (perf_counter_ns()-start)/1e6
            run = native_control(trial['prompt'],panel['clock'],grounded_evidence=evidence,max_tokens=2048,
                                 on_event=lambda event: guard.check() if guard.error else None)
            row = {k:run[k] for k in ('id','answer','engine_timings','prompt_rows','decode_rows','finish_reason')}
            row.update(scored=scored,wall_ms=(perf_counter_ns()-start)/1e6,ocr_ms=ocr_ms,
                       rendered_prompt_sha256=sha256(run['rendered_prompt'].encode()).hexdigest())
            rows.append(row)
            guard.check()
    assert rows[0]['rendered_prompt_sha256']==rows[1]['rendered_prompt_sha256']
    args.output.write_text(json.dumps(dict(prompt=trial['prompt'],image_sha256=original,evidence=evidence,
                                           runs=rows),indent=2,ensure_ascii=False)+'\n')
    print(rows[1]['wall_ms'],rows[1]['prompt_rows'],rows[1]['decode_rows'],rows[1]['answer'])

if __name__ == '__main__':
    main()
