"""Run in an unused output directory with fresh checkpoint state. One new process per prompt."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
GEN = ROOT / 'research/scene-renderer/generate.py'
if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', type=Path, required=True)
    ap.add_argument('--store', type=Path, required=True)
    args = ap.parse_args()
    if args.store.exists():
        raise SystemExit('Use a new checkpoint directory for the experiment.')
    for case in json.loads((HERE/'panel.json').read_text())['cases']:
        mode = 'anpm-enabled' if case['id'] == 'cold' else 'anpm-only'
        proc = subprocess.run([sys.executable,str(GEN),'--mode',mode,'--store',str(args.store),
                               '--out',str(args.runs/case['id']),'--prompt',case['prompt'],'--max-tokens','1728'],
                               text=True, capture_output=True)
        print(case['id'],proc.returncode,proc.stdout.strip(),proc.stderr.strip()[-800:],flush=True)
        if proc.returncode not in (0,2):
            raise SystemExit(proc.returncode)
