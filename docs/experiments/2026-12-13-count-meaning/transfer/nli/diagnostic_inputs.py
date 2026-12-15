from pathlib import Path
import json
from hashlib import sha256
from develop import data
D=Path(__file__).resolve().parent;E=D.parent.parent/'evaluation'
read=lambda p:json.loads(p.read_bytes());j=[r for r in read(E/'panel.json')['rows'] if r['id'][0] in 'JV']
blocked={sha256(r['prompt'].encode()).hexdigest() for r in j}
rows,h,l,c=data();training=[r for r in rows if r.get('source_group') not in blocked and sha256(r['prompt'].encode()).hexdigest() not in blocked]
root=Path.home()/'.local/state/anpm/pathways/count-scope-evidence'
quad=next(root.glob('count-typed-clause-contrasts-v1/*/qualified.json'))
from moc_count_scope import GUARDS
for v in read(quad)['examples']:
    for field,pos in [('phrase',True),('contrary',False)]:
        g=v['guard'];q=v[field];ns=dict(zip(('slots_noun','choices_noun','outcomes_noun'),v['type_nouns']))
        training.append(dict(prompt=q,label_id=v['verifier_ids'][-1],names=ns,qualified=pos,
            annotation={**{k:pos or k!=g for k in GUARDS},**{k+'_evidence':q if k==g else '' for k in GUARDS}}))
(D/'through-h-training.json').write_text(json.dumps(training))
(D/'release-primary.json').write_text(json.dumps([dict(id=r['id'],prompt=r['prompt'],qualified=r['policy']=='count') for r in j]))
