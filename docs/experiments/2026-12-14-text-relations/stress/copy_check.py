"""Search both sides of the two original role lessons for the ablation's four new fields."""
import json,re
from hashlib import sha256
from pathlib import Path
from common import D,digest

data=json.loads((D/"ablate-first/summary.json").read_bytes())
observed={s for d in data['fields'].values() for s,k in d.items() if not k['in_original_candidate_list']}
assert len(observed)==4
phrases={x:re.compile(r'\b'+x.replace('@0','(?-i:[A-Z][a-z]+)').replace('@1','(?-i:[A-Z][a-z]+)')+r'\b',re.I) for x in observed}
folder=Path.home()/'.cache/anpm/study/2026-12-14-text-relations/evidence/actor-projection.v1'
records={}
for text in json.loads((D.parent/'teaching/inputs.json').read_bytes()).values():
    srcid=sha256(text.encode()).hexdigest()
    for src in folder.glob(f'*/{srcid}/*.json'):
        data=json.loads(src.read_bytes())
        if not isinstance(data,dict):continue
        teacher=data.get('native') or data.get('source',{}).get('native')
        if not teacher:continue
        fields=[teacher['rendered_prompt'],teacher['answer']]
        records[teacher['id']]=dict(receipt=str(src.relative_to(folder)),checksum=digest(src),
            matched_forms=[x for x,r in phrases.items() if any(r.search(' '.join(s.split())) for s in fields)])
hits=[k for k,v in records.items() if v['matched_forms']]
print(len(records),hits)
dest=D/"copy-check.json"
with dest.open("x") as f:json.dump(dict(fields=sorted(phrases),hits=hits,calls=records),f,indent=2)
