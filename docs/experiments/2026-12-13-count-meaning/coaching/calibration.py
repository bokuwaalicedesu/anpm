"""Register the already-scored paired boundaries for future training releases."""
import json
from hashlib import sha256
from pathlib import Path
from moc_router_cycle import _save
here=Path(__file__).resolve().parent
if not (here.parent/'evaluation/after.json').exists():raise RuntimeError('The independent evaluation must precede coaching')
panel=json.loads((here.parent/'evaluation/panel.json').read_bytes())['rows']
rows=[dict(label_id=x['id'],prompt=x['prompt'],qualified=False,annotation={}) for x in panel if x['group']=='Fresh paired boundaries']
directory=Path.home()/'.local/state/anpm/pathways/count-scope-evidence/calibration'
destination=directory/(sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()+'.json')
_save(destination,rows)
print(destination.name,len(rows))
