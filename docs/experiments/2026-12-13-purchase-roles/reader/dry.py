import json
from pathlib import Path
from moc_purchase_roles import compile_model,Reader,_validate
from moc_admission import ram_admission_store
d=Path(__file__).resolve().parents[1]
rows=[]
for f in (d/'acquisition'/'work').glob('*/grounded.json'):
    row=json.loads(f.read_bytes());rows.append(dict(row,qualified=True))
original=json.loads((d.parent/'2026-12-13-count-meaning/phase3/unit-price/independent/panel.json').read_bytes())
model,err=compile_model(ram_admission_store(),rows)
print(len(rows),err)
if model:
    reader=Reader(model)
    for r in original:
        result=reader.read(r['prompt'])
        print(r['ordinal'],result[0] if result else None)
    print(_validate(reader,rows,[r for r in original if r['amount'] is None]))
