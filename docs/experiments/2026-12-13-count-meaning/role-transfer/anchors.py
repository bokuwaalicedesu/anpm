import json
from pathlib import Path
from moc_count_operand_relations import train,rank,anchored,learn_anchors
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
from inkling import save_report
here=Path(__file__).resolve().parent
before=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after')
rows=reviewed_rows(before);bas=before.path/'count-scope-evidence'
for f in bas.glob('independent-count-pairs-v1/*/curriculum.json'):rows+=json.loads(f.read_bytes())['examples']
base=Path.home()/'.local/state/anpm/pathways/count-scope-evidence'
for kind in ('count-operand-interventions.v1','contextual-count-arguments.v2'):
    for f in base.glob(kind+'/*/decisions.json'):
        rows+=json.loads(f.read_bytes())['rows']
anchor=learn_anchors(rows);model=train(rows); scored=[]
for q in json.loads((here.parent/'evaluation/panel.json').read_bytes())['rows']:
    if q['group'] not in ('Fresh independent wording','Fresh paired boundaries'):continue
    a,b=anchored(anchor,q['prompt']),rank(model,q['prompt'])
    def grade(r):return (r[0].choices,r[0].slots) if r else None
    scored.append(dict(id=q['id'],anchor=grade(a),context=grade(b),qualified=q['policy']=='count',expected=[q['choices'],q['slots']]))
save_report(here/'anchored-roles.json',dict(anchors=len(anchor),training=len(rows),rows=scored))
print([(r['id'],r['anchor'],r['context']) for r in scored if r['qualified']])
