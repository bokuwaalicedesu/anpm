"""Verify basis guards after teaching new subjects and a universal item predicate."""
from coach import D,PRE,CACHE,identity,digest,RamAdmissions
from moc_purchase_roles import lookup
from moc_router_cycle import _save
import json
import sys
stores=[PRE['candidate'],CACHE/sys.argv[1]] if len(sys.argv)>1 else [PRE['candidate']]
oldpath=D.parent/'types/checks-guarded.json'
prior=json.loads(oldpath.read_bytes())['interventions']
extra=D/'basis-opposites.json'
new=[dict(prompt=s,cents=None) for s in json.loads(extra.read_bytes())]
from pathlib import Path
for target in stores:
    store=RamAdmissions(Path(target))
    generation,payload=identity(store)
    report={}
    for name,panel in [('actor_guards',prior),('basis_guards',new)]:
        cases=[]
        for r in panel:
            result=lookup(store,r['prompt'])
            actual=result[0] if result else None
            cases.append(dict(passed=actual==r['cents'],actual=actual))
        print(generation,name,sum(x['passed'] for x in cases),'of',len(panel))
        report[name]=cases
    _save(D/('guards-'+str(generation)+'.json'),dict(arms=report,payload=payload,actors_sha=digest(oldpath),basis_sha=digest(extra)))
