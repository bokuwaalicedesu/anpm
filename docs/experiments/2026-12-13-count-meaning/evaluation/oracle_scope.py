"""Intervene on the two operand witnesses, without changing any safety conditions or the store."""
import json
from collections import Counter
from unittest.mock import patch
from pathlib import Path
from moc_count_predicate_store import _latest,_unpack
from moc_ram import RamAdmissions
from moc_repeated_choices import Dimensions
h=Path(__file__).resolve().parent
data=json.loads((h/'after.json').read_bytes());store=RamAdmissions(Path(data['snapshot']))
_,pg=_latest(store);model=_unpack(pg[1]).model
choices_slots=[('four letters','three-letter'),('3 colors','5 numbered'),('six-sided','twice'),('five buttons','three moves'),
 ('three modes','four labeled'),('four colors','pair'),('five symbols','four numbered'),('either a high note or a low note','five-beat'),
 ('three available toppings','three labeled pizzas'),('Four designs','three tiles'),('six effects','three numbered channels'),
 ('A or B','four-character')]
items={r['id']:r for r in json.loads((h/'panel.json').read_bytes())['rows']};results=[]
for i,(cspan,sspan) in enumerate(choices_slots,1):
    orig=items[f'J{i:02}'];c=orig['choices'];s=orig['slots']
    for p in 'JV':
        case=items[f'{p}{i:02}'];text=case['prompt'];bound={}
        for k,phrase,value in [('choices',cspan,c),('slots',sspan,s)]:
            phrase=phrase if phrase in text else ('five buttons' if i==4 else phrase)
            at=text.index(phrase)
            bound[k]=dict(start=at,end=at+len(phrase),text=phrase,value=value)
        if i==8:bound['choices']['members']=['high','low']
        if i==12:bound['choices']['members']=['a','b']
        supplied=Dimensions(c,s),bound
        with patch.object(model,'numeric',return_value=supplied):
            result,why=model.inspect(text,supplied)
        results.append(dict(id=case['id'],supplied=bound,result=None if result is None else [result.choices,result.slots],proof=why))
(h/'oracle-primary-scope.json').write_text(json.dumps(results,indent=2)+'\n')
for p in 'JV':
 print(p,Counter(r['proof'].get('stop','local') for r in results if r['id'].startswith(p)))
 for r in results:
    if r['id'][0]==p:print(r['id'],str(r['proof'])[:130])
