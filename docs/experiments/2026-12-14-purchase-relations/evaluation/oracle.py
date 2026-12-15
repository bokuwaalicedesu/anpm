"""Check the same persisted graph with independently supplied, correctly bound ports after scoring."""
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json,sys
from pathlib import Path
h=Path(__file__).resolve().parent;sys.path.insert(0,str(h.parents[3]/'scripts'))
from moc_purchase_roles import _latest,decode
from moc_ram import RamAdmissions
from moc_receipt_algebra import run
from grade import expected_ports
a,cohort=sys.argv[1:];p=h/cohort
evidence=json.loads((p/(a+'.json')).read_bytes());store=RamAdmissions(Path(evidence['store']));key,encoded=_latest(store);reader=decode(encoded)
record=store.lookup_execution(reader.model['graph_key'])
assert sha256(record['program'][1].encode()).hexdigest()==reader.model['dependency']
out=[]
for case in json.loads((p/'panel.json').read_bytes()):
    ports=expected_ports(case,cohort=='historical')
    if not ports:continue
    values=dict(known_quantity=Fraction(ports['known_count']),unknown_quantity=Fraction(ports['target_count']),
                known_unit_price=Fraction(ports['known_price_cents'],100),total=Fraction(ports['total_cents'],100))
    value=100*run(reader.code,[values[n] for n in reader.operand_order])
    expected=Fraction(Decimal(str(case['amount'])))*100
    out.append(dict(id=case.get('id','H'+str(case['ordinal']).zfill(2)),expected_cents=int(expected),result_cents=str(value),
                    correct=value==expected,source='Evaluator-supplied typed inputs'))
data=dict(snapshot=evidence['store'],generation=key,graph_contract=reader.model['graph_key'],operand_order=reader.operand_order,rows=out)
(p/(a+'-oracle.json')).write_text(json.dumps(data,indent=2)+'\n')
print(sum(x['correct'] for x in out),'/',len(out),'with supplied ports only.')
