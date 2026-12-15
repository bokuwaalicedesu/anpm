"""Inspect only the already opened primary transfer and its paired controls."""
from pathlib import Path
from collections import Counter
import json,zlib
from base64 import b85decode
from moc_ram import RamAdmissions
from moc_count_predicate_store import _latest,Reader
from moc_count_operand_context import predict
here=Path(__file__).resolve().parent
store=RamAdmissions(Path(json.loads((here/'after.json').read_bytes())['snapshot']))
gen,p=_latest(store);data=json.loads(zlib.decompress(b85decode(p[1])))
reader=Reader(data)
items=json.loads((here/'panel.json').read_bytes())['rows'];out=[]
for case in items:
    if case['id'][0] not in 'JV':continue
    text=case['prompt'];dims,why=reader.read(text)
    out.append(dict(id=case['id'],prompt=text,roles=[dims.choices,dims.slots] if dims else None,detail=why))
(here/'first-primary-diagnostic.json').write_text(json.dumps(out,indent=2)+'\n')
for pre in 'JV':
 print(pre,Counter((r['detail'].get('stop'),str(r['detail'].get('missing',[]))) for r in out if r['id'][0]==pre))
 for r in out:
    if r['id'][0]==pre:print(r['id'],str(r['detail'])[:100])
