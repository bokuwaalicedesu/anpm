"""Re-test only qualifying training requests. Never reads a holdout panel."""
import json
import hashlib
from pathlib import Path
from moc_admission import ram_admission_store
from moc_purchase_roles import compile_model, select,Reader,snapshot_extensions
from moc_router_cycle import _save
D=Path(__file__).resolve().parent
store=ram_admission_store()
old=json.loads((store.path/"purchase-role-evidence/qualification-0.json").read_bytes())
rows=[]
for f in sorted((D.parent/"acquisition/work").glob("*/qualified.json")):
    record=json.loads(f.read_bytes())
    if record.get("qualified") is True:
        rows.append(record)
from moc_purchase_actors import annotated
rows=annotated(store,rows,limit=0)
extras=snapshot_extensions(store);extras.pop('semantics',None)
initial=old['rows'];controls=old['controls'][:]
for row in rows:
    controls.extend(q['prompt'] for q in row['checks'] if q.get('label')=='bundle-opposite' or q.get('role_conflict'))
chosen,report=select(store,rows,controls,extensions=extras,incumbent=initial)
program,errors=compile_model(store,chosen,extensions=extras)
assert not errors,errors
reader=Reader(program);results={}
for row in rows:
    out=reader.read(row["prompt"])
    results[row['source_id']]=out
    print(row['source_id'][:8],row['cents'],out[0] if out else 'defer')
report['arm']='source-representation (semantic proposal lane disabled)'
report['results']=results
report['source_count']=len(rows)
report['controls']=len(controls)
report['sha256_json']=hashlib.sha256(json.dumps(program,sort_keys=True).encode()).hexdigest()
_save(D/'preflight.json', report)
print({k:v for k,v in report.items() if k in ['retained','received','checks','source_hits','controls','withheld']})
