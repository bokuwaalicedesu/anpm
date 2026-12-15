"""Preregister clause recombination separately from ordinary independently written evaluation."""
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
import json,re
from pathlib import Path
from moc_count_scope_teacher import reviewed_rows
from moc_count_scope import _load,_latest
from moc_ram import RamAdmissions
h=Path(__file__).resolve().parent
store=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after')
originals=reviewed_rows(store); qualified={r['label_id'][:8]:r for r in originals if r.get('qualified')}
teacher=json.loads((h.parents[1]/'language/ordered-assignment-meaning-v2.json').read_bytes())['pairs']
natural=next(p for p in teacher if p['positive'].startswith('In the puzzle, every slot keeps'))
assert natural['teacher_id'] and natural['verifier_id']
def donor(prefix,phrase):
    r=qualified[prefix]
    assert phrase.casefold() in r['prompt'].casefold(),(prefix,phrase)
    return dict(inkling_id=r['label_id'],phrase=phrase)
lay=[donor('31ed5ddf','A strip carries exactly six stamps in sequence'),
     donor('727dc0a0','A puzzle lock has two slots'),
     donor('e8902f91','the machine stamps three ordered marks')]
offer=[donor('31ed5ddf','Select one of three designs for each stamp'),
       donor('e8902f91','Each mark must be any one of eight glyphs'),
       donor('727dc0a0','Each holds a peg in one of six colors')]
fill=donor('f818a558','Fill all positions')
reuse=donor('3e14d9a8','The choices do not constrain each other, so a symbol may recur')
order=donor('f818a558','Order is significant')
goal=donor('31ed5ddf','Count the possible finished strips')
negative='Once a design is used, that same design cannot be used again.'
unspecified='The policy for using a design again has yet to be decided.'
nums='zero one two three four five six seven eight nine ten eleven twelve'.split()
# Deterministic schedule fixed before any of the three arms are run; every eligible program is scored.
tasks=[('sampler','patch','motif',4,3),('mural','tile','shade',5,2),
       ('bookmark','mark','pattern',3,4),('frieze','panel','emblem',6,3),
       ('tapestry','stripe','color',4,5),('necklace','bead','shape',7,2),
       ('poster','square','icon',3,5),('stencil','window','symbol',5,4)]
rows=[]
frames={re.sub(r'\W+',' ',r['prompt'].casefold()).strip() for r in originals}
model=_load(_latest(store)[1][1])
for i,(thing,unit,choice,c,s) in enumerate(tasks):
    a=i%3;b=(i+1)%3
    layout=[f'A {thing} carries exactly {nums[s]} {unit}s in sequence.',f'A {thing} has {nums[s]} {unit}s.',f'The {thing} contains {nums[s]} ordered {unit}s.'][a]
    supply=[f'Select one of {nums[c]} {choice}s for each {unit}.',f'Each {unit} must be any one of {nums[c]} {choice}s.',f'Each {unit} holds one of {nums[c]} {choice}s.'][b]
    affirmative=f'The choices do not constrain each other, so a {choice} may recur.' if i%2 else f'Every {unit} keeps the same {nums[c]} {choice}s available.'
    last=f'Count the possible finished {thing}s.'
    idnum=f'{i+1:02}'
    for prefix,group,guard,policy in [('RC','Recombined clauses · eligible',affirmative,'count'),
       ('RM','Recombined clauses · reuse unresolved',unspecified.replace('design',choice),'clarify or defer'),
       ('RN','Recombined clauses · repeats forbidden',negative.replace('design',choice),'strict defer')]:
        text=' '.join([layout,supply,fill['phrase']+'.',order['phrase']+'.',guard,last])
        assert re.sub(r'\W+',' ',text.casefold()).strip() not in frames
        # Reject any known whole-source matching frame before observing ordinary serving results.
        first=model.predict(text)
        assert first is None or 'exact' not in str(first[1].get('kind','')).lower(),first
        rows.append(dict(id=prefix+idnum,group=group,prompt=text,policy=policy,
            choices=c if prefix=='RC' else None,slots=s if prefix=='RC' else None,
            expected=sum(1 for _ in product(range(c),repeat=s)) if prefix=='RC' else None,
            issue=None if prefix=='RC' else 'Reuse is unresolved.' if prefix=='RM' else 'Reuse is forbidden.',
            clarification_cues=['repeat','reuse','again','more than once'],
            fragments=dict(layout=lay[a],supply=offer[b],fill=fill,order=order,goal=goal,
                independent=(reuse if i%2 else dict(inkling_id=natural['teacher_id'],verifier=natural['verifier_id'],phrase=natural['positive'])))))
p=h/'panel.json'
with p.open('x') as f:f.write(json.dumps(dict(rows=rows),indent=2)+'\n')
(h/'freeze.json').write_text(json.dumps(dict(panel_sha256=sha256(p.read_bytes()).hexdigest(),count=len(rows),utc=datetime.now(timezone.utc).isoformat(),
  source='Eight predeclared cross-source clause assemblies with changed context nouns, role nouns and quantities; eight unasserted reuse, eight forbidden reuse. Recombined interpolation only. Zero full questions copied.'),indent=2)+'\n')
