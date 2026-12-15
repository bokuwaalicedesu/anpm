from pathlib import Path
import json
d=Path(__file__).resolve().parent
ids={}
roots=[d/'native',d/'language-native',d/'goal-native',d/'release-store/receipt-equation-evidence',d/'targeted-store/receipt-equation-evidence']
for p in (f for base in roots for f in base.rglob('*.json')):
 row=json.loads(p.read_bytes());v=row.get('native',{}) if isinstance(row,dict) else {}
 if v.get('id'):ids[v['id']]=dict(id=v['id'],prompt_positions=v['prompt_rows'],decode_positions=v['decode_rows'],finish=v['finish_reason'],elapsed_ms=v['elapsed_ms'],path=str(p.relative_to(d)))
out=dict(unique_native_calls=len(ids),prompt_positions=sum(r['prompt_positions'] for r in ids.values()),decode_positions=sum(r['decode_positions'] for r in ids.values()),elapsed_native_ms=sum(r['elapsed_ms'] for r in ids.values()),receipts=list(ids.values()))
(d/'native-cost.json').write_text(json.dumps(out,indent=2)+'\n')
print({k:v for k,v in out.items() if k!='receipts'})
