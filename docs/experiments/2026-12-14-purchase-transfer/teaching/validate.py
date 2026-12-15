"""Read the nominated packed candidate and grade only the developer controls."""
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns
import sys

from moc_ram import RamAdmissions
from moc_purchase_roles import _latest,lookup
from moc_router_cycle import _save

base = Path(__file__).parent
tag = sys.argv[1]
report_file = Path(sys.argv[2]) if len(sys.argv)>2 else base/(tag+'-production.json')
record = json.loads(report_file.read_bytes())
store = RamAdmissions(Path(record['candidate']))
generation,raw = _latest(store)
expected_sha = record['hash']
assert sha256(raw.encode()).hexdigest()==expected_sha and generation==record['generation']
code = {p.name:sha256(p.read_bytes()).hexdigest() for p in Path('scripts').glob('moc_purchase*.py')}
expected_code = {Path(name).name: value for name, value in record["code"].items()}
assert all(v==expected_code[k] for k,v in code.items())
report = dict(payload_sha256=expected_sha,modules=code,generation=generation,panels={})
for source in ('development-cases.json','contrasts.json','pressure-inputs.json'):
    path = base.parents[1]/"2026-12-14-purchase-relations"/"reader"/source
    cases = json.loads(path.read_bytes())
    results = []
    for seq,case in enumerate(cases,1):
        expected = case.get('cents') if source=='pressure-inputs.json' else case['expected']
        begin = perf_counter_ns()
        result = lookup(store,case['prompt'])
        took = perf_counter_ns()-begin
        observed = result[0] if result else None
        results.append(dict(index=seq,expected=expected,observed=observed,
                            correct=(observed==expected),lookup_ns=took,trace=result[1] if result else None))
    good = sum(v['correct'] for v in results)
    positive = sum(v['expected'] is not None for v in results)
    wrong = sum(v['observed'] is not None and not v['correct'] for v in results)
    report['panels'][source] = dict(input_sha256=sha256(path.read_bytes()).hexdigest(),positive=positive,
                                   correct=good,total=len(results),wrong_accepts=wrong,results=results)
    print(source,good,len(results),'wrong accepts',wrong)
_save(base/('audit-'+tag+'.json'),report)
