"""Evaluate frozen development cases only. Both reader and API stay disconnected."""
from pathlib import Path
from fractions import Fraction
import json
from unittest.mock import patch
from time import perf_counter_ns
import sys
from coach import D,PRE,CACHE,identity,digest,RamAdmissions
from moc_purchase_roles import lookup
from moc_router_cycle import _save

tag=sys.argv[1]
root=Path(PRE["candidate"]) if tag=='baseline' else CACHE/tag
store=RamAdmissions(root)
inputs=D/"engineering.json"
cases=json.loads(inputs.read_bytes())
def agree(expect,result):
    if result is None or expect is None:return result is expect
    cents,details=result
    if cents!=expect['cents']:return False
    for role,port in details['ports'].items():
        actual=Fraction(port["value"])*(100 if role in ('known_unit_price','total') else 1)
        if actual!=expect[role]:return False
    return (details["items"]["known"]["unit_price"]["text"].lower()==expect["known"]
            and details["target"].lower()==expect["unknown"])
report=dict(identity=identity(store),fixture_sha256=digest(inputs),readings=[])
with patch("socket.socket.connect",side_effect=AssertionError("No transport")), \
     patch("moc_connected_teacher._complete",side_effect=AssertionError("Teacher disconnected")):
    for case in cases:
        before=perf_counter_ns()
        result=lookup(store,case["prompt"])
        duration=perf_counter_ns()-before
        report["readings"].append(dict(id=case['id'],eligible=bool(case["expected"]),
            passed=agree(case["expected"],result),result=result,duration_ns=duration))
rows=report['readings']
report['answers']=sum(bool(r["eligible"] and r["passed"]) for r in rows)
report['deferred']=sum(bool(not r["eligible"] and r["passed"]) for r in rows)
report['wrong']=[r["id"] for r in rows if r["result"] is not None and not r["passed"]]
report['missed']=[r["id"] for r in rows if not r["passed"] and not r["result"]]
_save(D/("engineering-"+tag+".json"),report)
print(report['answers'],report['deferred'],report['wrong'],report['missed'])
