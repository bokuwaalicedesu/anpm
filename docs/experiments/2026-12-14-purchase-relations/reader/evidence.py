"""Copy a small audit index of the exact denomination and buyer checks."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from moc_admission import ram_admission_store
from moc_purchase_curriculum import _folder
from moc_purchase_denominations import folder
from moc_router_cycle import _save
base=Path(__file__).resolve().parent
store=ram_admission_store()
sources=json.loads((base/'buyers.json').read_bytes())
files=[('currency',p) for p in sorted(folder(store).glob('*.json'))]
for sid in sorted(sources):
    files.extend(('buyer',p) for p in sorted((_folder(store)/'buyer-references'/sid).glob('*.json')))
observations=[]
for group,path in files:
    rec=json.loads(path.read_bytes())
    if not isinstance(rec,dict) or 'native' not in rec:continue
    teacher=rec['native']
    observations.append(dict(group=group,id=teacher['id'],evidence_file=str(path),sha256=sha256(path.read_bytes()).hexdigest(),
                         prompt_positions=teacher['prompt_rows'],decode_positions=teacher['decode_rows'],
                         elapsed_ms=teacher['elapsed_ms'],finish=teacher.get('finish_reason')))
summary={}
for group in ('buyer','currency'):
    subset=[x for x in observations if x['group']==group]
    summary[group]={'calls':len(subset),'prompt':sum(v['prompt_positions'] for v in subset),
                    'decode':sum(v['decode_positions'] for v in subset),
                    'call_seconds':sum(v['elapsed_ms'] for v in subset)/1000}
_save(base/'additional-evidence.json',dict(observations=observations,summary=summary))
print(summary)
