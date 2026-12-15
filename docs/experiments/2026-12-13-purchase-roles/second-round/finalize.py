from pathlib import Path
import json
from moc_router_cycle import _save
d=Path(__file__).resolve().parent
rows=[]
for c in sorted((d/'work').iterdir()):
 r=json.loads((c/'decision.json').read_bytes());orig=c/'initial-decision.json'
 if orig.exists():r['initial']=json.loads(orig.read_bytes())
 record=json.loads((c/'qualified.json').read_bytes())
 r['ports']={k:v['text'] for k,v in record['ports'].items()}
 r['referents']=record.get('referents',[])
 r['probes']=[dict(kind=x['label'],actual=x['actual'],expected=x['expected'],id=x['id']) for x in record['checks']]
 rows.append(r)
assert len(rows)==4 and all(x['status']=='qualified' for x in rows)
_save(d/'final-acquisition.json',rows)
