import json
from pathlib import Path
from moc_purchase_roles import compile_model,Reader,_validate
from moc_admission import ram_admission_store
d=Path(__file__).resolve().parents[1]
rows=[x for f in (d/'acquisition').glob('*.json') if isinstance((x:=json.loads(f.read_bytes())),dict) and x.get('qualified') is True]
orig=json.loads((d.parent/'2026-12-13-count-meaning/phase3/unit-price/independent/panel.json').read_bytes())
model,errs=compile_model(ram_admission_store(),rows);assert not errs,errs
reader=Reader(model);out=[]
for r in json.loads((d/'reader/composition.json').read_bytes()):
    obj=reader.read(r['prompt']);cents=obj[0] if obj else None
    out.append(dict(**r,actual=cents,correct=cents==r['expected_cents'],proof=obj[1] if obj else None))
(d/'reader/composition-results.json').write_text(json.dumps(out,indent=2)+'\n')
print([(r['id'],r['actual'],r['correct']) for r in out]);print(_validate(reader,rows,[r for r in orig if r['amount'] is None]))
