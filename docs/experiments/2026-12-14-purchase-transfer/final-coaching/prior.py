"""Verify prior engineering controls and buyer vocabulary without any model calls."""
from pathlib import Path
from fractions import Fraction
import json
import sys
from unittest.mock import patch

from coach import D,PRE,CACHE,identity,digest,RamAdmissions
from moc_purchase_roles import _latest,lookup,decode
from moc_router_cycle import _save


def agree(expect,result):
    if result is None or expect is None:
        return result is expect
    cents,details=result
    if cents!=expect['cents']:
        return False
    for role,port in details['ports'].items():
        actual=Fraction(port["value"])*(100 if role in ('known_unit_price','total') else 1)
        if actual!=expect[role]:
            return False
    return (details["items"]["known"]["unit_price"]["text"].lower()==expect["known"]
            and details["target"].lower()==expect["unknown"])


def classes(store):
    return decode(_latest(store)[1]).model['buyer_types']['classes']


tag=sys.argv[1]
base=RamAdmissions(Path(PRE["candidate"]))
store=RamAdmissions(CACHE/tag)
report=dict(identity=identity(store),panels={},same_classes=classes(base)==classes(store))
assert identity(store)[1]==json.loads((D/(tag+'.json')).read_bytes())['hash']
with patch("socket.socket.connect",side_effect=AssertionError("No transport")), \
     patch("moc_connected_teacher._complete",side_effect=AssertionError("Teacher disconnected")):
    for p in ('types/checks-guarded.json','recovery/basis-opposites.json','recovery/engineering.json'):
        path=D.parent/p
        cases=json.loads(path.read_bytes())
        if isinstance(cases,dict):
            cases=cases['interventions']
        results=[]
        for idx,row in enumerate(cases):
            if isinstance(row,str):
                row=dict(prompt=row,cents=None)
            result=lookup(store,row['prompt'])
            value=result[0] if result else None
            if 'expected' in row:
                ok=agree(row['expected'],result)
            else:
                ok=row['cents']==value
            results.append(dict(index=idx,passed=ok,value=value))
        good=sum(v['passed'] for v in results)
        print(p,good,len(results))
        report['panels'][p]=dict(input_sha256=digest(path),good=good,total=len(results),results=results)
print('same WordNet classes:', report['same_classes'])
_save(D/("prior-"+tag+".json"),report)
