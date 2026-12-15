"""Verify which timed names and combined field forms appear in a nominated lesson ledger."""
from common import D,save,digest
from pathlib import Path
import json,sys,re

nomination=Path(sys.argv[1])
out=D/(sys.argv[2]+".json")
forms=json.loads((D/'copy-check.json').read_bytes())["fields"]
terms=[*forms,"Anika","Tomas","Clara","Lloyd","Vera","Imani"]
actor='(?-i:[A-Z][a-z]+)'
regexes={term:re.compile(r'\b'+term.replace('@0',actor).replace('@1',actor)+r'\b',re.I) for term in terms}
ids={}
hits={t:[] for t in terms}
for p in sorted((nomination/'actor-projection.v1').rglob('*.json')):
    obj=json.loads(p.read_bytes())
    if not isinstance(obj,dict):continue
    n=obj.get("native") or (obj['source'].get("native") if isinstance(obj.get('source'),dict) else None)
    if not n:continue
    if n['id'] in ids:continue
    ids[n['id']]=[str(p.relative_to(nomination)),digest(p)]
    for term,rx in regexes.items():
        if any(rx.search(' '.join(text.split())) for text in [n["answer"],n["rendered_prompt"]]):
            hits[term].append(n["id"])
assert ids
print(len(ids),{k:len(v) for k,v in hits.items()})
save(out,dict(source=str(nomination),calls=ids,matched=hits))
