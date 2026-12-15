"""Train a controlled quantifier alternative only when the full named-item queries discriminate the unknown and known price."""
import json,re,sys,os
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from worked import money
from moc_router_cycle import _save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
folder=d/'goal-native'
ops=json.loads((d/'goal-operators.json').read_bytes());ledger=[]
for i,r in enumerate(ops):
 if not r['qualified']:continue
 ledger.append(r)
 # Only instantiate directly quantified individual nouns. "One of the
 # different products" and other number-bearing structures cannot enter.
 if 'one lantern' not in r['template']:continue
 for marker in ('each',):
    target=r['template'].replace('one lantern',marker+' lantern');checks=[]
    for k,z in enumerate(r['checks']):
        if 'one ' not in z['prompt']:continue
        origin=z['prompt'][:z['prompt'].rindex('?')]
        actual=origin[:origin.rindex('one ')] +marker+' '+origin[origin.rindex('one ')+4:]+'?'
        rid,num=money(folder,'individual-'+str(i)+'-'+str(k),actual)
        checks.append(dict(prompt=actual,expected=z['expected'],actual=num,id=rid))
    ledger.append(dict(template=target,author=r['author'],checks=checks,qualified=len(checks)==2 and all(a['expected']==a['actual'] for a in checks)))
 _save(d/'goal-forms.json',ledger)
