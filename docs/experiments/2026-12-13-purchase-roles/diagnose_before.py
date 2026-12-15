"""Separate the old receipt key, numerical program and request-level fallback."""
import json
from pathlib import Path
from fractions import Fraction
from moc_receipt_equation import contract
from moc_receipt_algebra import quantities,run
from moc_ram import RamAdmissions
from moc_context_links import contract_id
from inkling import save_report
d=Path(__file__).resolve().parent
old=d.parent/"2026-12-13-count-meaning/phase3/unit-price"
basis=json.loads((old/"personal-publication.json").read_bytes())['contract_id']
profile=RamAdmissions(Path.home()/".local/state/anpm/pathways")
previous=profile.lookup_execution_id(basis)
from base64 import b85decode
import zlib
frame=json.loads(zlib.decompress(b85decode(previous['program'][1])))
program=bytes.fromhex(frame['program'])
f=json.loads((old/'independent/panel.json').read_bytes())
# Roles supplied by the independent arithmetic reference, strictly for this
# diagnostic. These values are never used to train or serve the new router.
with_roles=[(2,3,6,39),(5,8,3,79),(4,6,7,58),(3,2,16,'87.50')]
rows=[]
for row,nums in zip(f[:4],with_roles,strict=True):
    q=row['prompt'];key=contract(q)
    raw=run(program,[Fraction(x) for x in nums])
    rows.append(dict(id=row['ordinal'],prompt=q,old_extracted_ports=quantities(q),
                     old_key=contract_id(key) if key else None,
                     key_found=bool(key and profile.lookup_execution(key)),
                     arithmetic_with_given_roles=str(raw),expected=str(Fraction(str(row['amount'])))))
assert all(r['arithmetic_with_given_roles']==r['expected'] for r in rows)
save_report(d/'diagnosis-before.json',dict(old_program=program.hex(),old_contract=basis,rows=rows))
for r in rows:print(r['id'],len(r['old_extracted_ports']),r['old_key'] is not None,r['key_found'],r['arithmetic_with_given_roles'])
