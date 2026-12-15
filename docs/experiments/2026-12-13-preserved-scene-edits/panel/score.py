"""Run the frozen old panel verbatim or the independent preservation stress panel."""
from hashlib import sha256
from pathlib import Path
import json
import os
import argparse
from unittest.mock import patch
import sys

HERE=Path(__file__).resolve().parent
OLD=HERE.parents[1]/'2026-12-13-ring-color-followup/independent'
sys.path.insert(0,str(OLD))
import study as grader

parser=argparse.ArgumentParser()
parser.add_argument('arm',choices=['initial','initial-local','trained','ablated'])
parser.add_argument('panel',choices=['original','reserve'])
parser.add_argument('--bank',type=Path,required=True)
parser.add_argument('--source-store',type=Path,required=True)
args=parser.parse_args()
f=HERE/('panel.json' if args.panel=='original' else 'reserve.json')
sums=(HERE/'initial/hashes.sha256').read_text()
assert grader.digest(f) in sums
target=json.loads(f.read_bytes())
if args.panel=='original':
    assert f.read_bytes()==(OLD/'panel.json').read_bytes()
else:
    target['source_runs']=grader.panel['source_runs'][1:]
base=HERE/args.arm/args.panel
base.mkdir(parents=True,exist_ok=True)
# Reuse the actual previously frozen pixel grader and renderer protocol unchanged.
grader.panel=target
grader.HERE=base
from moc_client import TEACHER_BLOCKED
real_run=grader.run_scene
def local_run(prompt,mode,*remaining,**kwargs):
    return real_run(prompt,"anpm-only",*remaining,**kwargs)
token=TEACHER_BLOCKED.set(True)
try:
    with patch.object(grader,'run_scene',local_run), patch.object(sys,'argv',['study.py','after','--bank',str(args.bank.resolve()),'--source-store',str(args.source_store.resolve())]):
        grader.main()
finally:
    TEACHER_BLOCKED.reset(token)
