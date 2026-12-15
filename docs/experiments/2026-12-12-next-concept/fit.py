"""Fit the opt-in int8 selector from qualified teacher-labelled lessons."""
import argparse
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_next_concept import fit,model_file
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--receipts',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
args=p.parse_args()
report=json.loads(args.receipts.read_text())
if len(report['examples'])!=sum(len(v) for v in json.loads((HERE/'lessons.json').read_text()).values()):
    raise ValueError("Training receipts are incomplete")
model=fit(report['examples'])
args.output.write_text(model_file(model))
print(model['qualified_examples'],len(model['witnessed']),args.output.stat().st_size)
