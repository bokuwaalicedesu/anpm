"""Check changed numbers and reversed price ownership on the two acquired forms."""
from pathlib import Path
from fractions import Fraction
from time import perf_counter_ns
import json
import sys
from unittest.mock import patch
from coach import D,CACHE,PRE,digest,identity,RamAdmissions
from moc_purchase_roles import lookup
from moc_router_cycle import _save

cases=[]
forms=[("L01",4,6,125,4010,"whistle","shirt","A local club",
         lambda c,d:f"Every {c} cost $1.25. A local club bought 4 whistles and 6 shirts for $40.10. How much did one {d} cost?"),
       ("L03",5,3,240,3180,"flute","drum","A local school",
         lambda c,d:f"A local school paid $31.80 for 5 flutes and 3 drums. If each {c} was $2.40, how much was each {d}?")]
for source,k,u,p,t,known,target,buyer,prompt in forms:
    for reverse in (False,True):
        i,j,c,d=(u,k,target,known) if reverse else (k,u,known,target)
        value=Fraction(t-i*p,j)
        assert value.denominator==1 and value>0
        text=prompt(c,d)
        stem=source+'-'+('reverse-' if reverse else 'forward-')
        for form,wording in [('original-buyer',text),('named-buyer',text.replace(buyer,'Karen'))]:
            cases.append(dict(name=stem+form,prompt=wording,cents=int(value),known=c,target=d,inputs=[i,j,p,t]))
        for tag,wrong in [
            ("buyer-disjunction",text.replace(buyer,buyer+' or another school')),
            ("unknown-buyer-scope",text.replace(buyer,buyer+' may have')),
            ("unmatched-charge",text+' The total also includes a delivery fee.'),
            ("unpriced-owner",text.replace(' '+c+' ',' oven ',1)),
            ("wrong-basis",text.replace(' '+c+' ',' pack of '+c+'s ',1)),
            ("wrong-goal",text+' Give only the combined price of both groups.')
        ]:
            assert wrong!=text
            cases.append(dict(name=stem+tag,prompt=wrong,cents=None))
fixtures=D/'changes.json'
if not fixtures.exists():_save(fixtures,cases)
assert json.loads(fixtures.read_bytes())==cases
tag=sys.argv[1]
path=Path(PRE["candidate"]) if tag=='baseline' else CACHE/tag
store=RamAdmissions(path)
report={'cases':[],'corpus_sha256':digest(fixtures),'candidate':identity(store)}
with patch("socket.socket.connect",side_effect=AssertionError("Network disabled")), \
     patch("moc_connected_teacher._complete",side_effect=AssertionError("Teacher disabled")):
    for case in cases:
        start=perf_counter_ns()
        result=lookup(store,case["prompt"])
        elapsed=perf_counter_ns()-start
        cents=result[0] if result else None
        ok=cents==case['cents']
        if result and case['cents']:
            binding=result[1]
            ports=binding['ports']
            actual=[Fraction(ports[n]['value'])*(100 if n in ('known_unit_price','total') else 1)
                    for n in ('known_quantity','unknown_quantity','known_unit_price','total')]
            ok=ok and actual==case['inputs'] and binding['target']==case['target']
            ok=ok and binding['items']['known']['unit_price']['text']==case['known']
        report['cases'].append(dict(name=case['name'],positive=case['cents'] is not None,
                                    result=result,passed=ok,lookup_ns=elapsed))
_save(D/('changes-'+tag+'.json'),report)
print('answers',sum(x['passed'] and x['positive'] for x in report["cases"]),
      'safe',sum(x['passed'] and not x['positive'] for x in report["cases"]))
