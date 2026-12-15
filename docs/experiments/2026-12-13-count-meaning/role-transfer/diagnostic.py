from pathlib import Path
import json
from moc_count_operand_relations import train,rank
from moc_count_scope_teacher import reviewed_rows
from moc_count_operand_lessons import VERSION
from moc_ram import RamAdmissions
from inkling import save_report
here=Path(__file__).resolve().parent
store=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after');rows=reviewed_rows(store)
base=store.path/'count-scope-evidence'
for p in base.glob('independent-count-pairs-v1/*/curriculum.json'):
    rows+=json.loads(p.read_bytes())['examples']
newbase=Path.home()/'.local/state/anpm/pathways/count-scope-evidence'
ledger=next(newbase.glob(VERSION+'/*/decisions.json'),None)
extra=json.loads(ledger.read_bytes())['rows'] if ledger else []
panel=json.loads((here.parent/'evaluation/panel.json').read_bytes())['rows']
for name,batch in (('initial',rows),('augmented',rows+extra)):
    model=train(batch);scores=[]
    for row in panel:
        if row['group'] not in ('Fresh independent wording','Fresh paired boundaries'):continue
        result=rank(model,row['prompt']);dims=result[0] if result else None
        scores.append(dict(id=row['id'],bound=[dims.choices,dims.slots] if dims else None,
                           was_positive=row['policy']=='count',correct=bool(dims and (dims.choices,dims.slots)==(row['choices'],row['slots']))))
    print(name,'extra',len(extra),'positive proposed correctly',sum(r['was_positive'] and r['correct'] for r in scores),'wrong',sum(r['was_positive'] and r['bound'] is not None and not r['correct'] for r in scores),scores[:12])
    save_report(here/(name+'-roles.json'),dict(extra=len(extra),rows=scores,training_count=len(batch)))
