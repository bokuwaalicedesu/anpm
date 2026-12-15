from pathlib import Path
import sys
from train import one,json,d
for src in json.loads((d/'observed.json').read_bytes()):
 if src['id'] in sys.argv[1:]:
    prior=d/'work'/src['id']/'decision.json'
    if prior.exists():
        snapshot=prior.with_name('initial-decision.json')
        if not snapshot.exists():snapshot.write_bytes(prior.read_bytes())
    print(one(src),flush=True)
