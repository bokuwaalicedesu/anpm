"""Evaluate each candidate on complete older families and local boundary cases only."""
import argparse, json
from pathlib import Path
from moc_count_meaning import build, Predicates
from moc_count_operand_context import build as build_operands,predict as predict_operands
from moc_count_scope_teacher import reviewed_rows
from moc_admission import ram_admission_store
here=Path(__file__).resolve().parent
older=here.parents[1]/'2026-12-13-count-scope'
def read(p):return json.loads(p.read_bytes())
def data():
    cases=[*read(older/'evaluation/panel.json')['rows'],*read(here/'release-controls.json')]
    rows=reviewed_rows(ram_admission_store())
    until=here.parent/'acquisition/lessons'
    field=next((Path.home()/'.local/state/anpm/pathways/count-scope-evidence/independent-count-pairs-v1').glob('*/curriculum.json'),None)
    if field:rows.extend(read(field)['examples'])
    hints=read(older/'guard-language/qualified-v3.json')
    bank=next((Path.home()/'.local/state/anpm/pathways/count-scope-evidence/meaning-examples').glob('*/ordered-assignment-meaning-v2/checked.json'),None)
    if bank:hints+=read(bank)['pairs']
    saved=next((Path.home()/'.local/state/anpm/pathways/count-scope-evidence/count-predicate-lexicon-v1').glob('*/verified.json'),None)
    upgraded=saved and saved.parent/'interventions/verified.json'
    lex=read(upgraded or saved) if upgraded and upgraded.exists() else read(saved) if saved else {}
    return rows,hints,lex,cases
def run():
    rows,hints,lex,cases=data()
    report=[]
    for leave in (True,False):
        h={q['prompt'] for q in cases if q['id'].startswith(('H','K','A'))}
        selection=[r for r in rows if not leave or r['prompt'] not in h]
        model=Predicates(build(selection,hints,lex));role=build_operands(selection)
        o=[]
        for case in cases:
            t=case['prompt'];b=predict_operands(role,t); dims,why=model.inspect(t,b)
            o.append({'id':case['id'],'scope':None if not dims else [dims.choices,dims.slots],'roles':None if not b else [b[0].choices,b[0].slots],
                      'grade':('wrong' if dims and [dims.choices,dims.slots]!=[case['choices'],case['slots']] else 'hit' if dims else 'defer'),'details':why})
        report.append(o)
        print('held group' if leave else 'all',sum(r['grade']=='hit' for r in o),[(r['id'],r['grade']) for r in o if r['grade']=='wrong'])
        print([(x['id'],x['details'].get('stop'),x['details'].get('missing') or x['details'].get('words')) for x in o if x['id'].startswith('H')])
    (here/'development-inspect.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':run()
