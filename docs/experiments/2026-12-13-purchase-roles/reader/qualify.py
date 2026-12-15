"""Inspect trained receipts and qualify a selection before an explicit deployment."""
import argparse,json
from pathlib import Path
from collections import Counter
from moc_admission import ram_admission_store
from moc_purchase_roles import select,publish,compile_model,Reader
from moc_router_cycle import _save

here=Path(__file__).resolve().parent
study=here.parent
def gather(store):
    rows={}
    from moc_receipt_role_teacher import teacher_folder
    for path in sorted(teacher_folder(store).glob("*/qualified.json")):
        data=json.loads(path.read_bytes())
        if data.get("qualified") is True:rows[data["source_id"]]=data
    for p in sorted((study/'acquisition').glob('*.json')):
        d=json.loads(p.read_bytes())
        if isinstance(d,dict) and d.get('qualified') is True:rows[d['source_id']]=d
    for filename in ("auxiliary-lessons.json","buyer-lessons.json"):
        if (study/filename).is_file():
            for d in json.loads((study/filename).read_bytes()):
                if d.get("qualified") is True:rows[d['source_id']]=d
    bank=store.path/'purchase-role-evidence'
    for glob in ("purchase-utterances.v1/*/receipt-*.json","purchase-role-natural-curriculum.v2/*/native-rewrites/*/rewrite-*.json","purchase-predicate-variation.v1/*/*/qualification.json","purchase-predicate-variation.v1/*/*/repair-qualification.json"):
        for p in sorted(bank.glob(glob)):
            d=json.loads(p.read_bytes())
            if d.get('decision')=='qualified' and isinstance(d.get('lesson'),dict) and d['lesson'].get('qualified') is True:
                r=d['lesson'];rows[r['source_id']]=r
    return list(rows.values())
def controls():
    baseline=json.loads((study.parent/'2026-12-13-count-meaning/phase3/unit-price/independent/panel.json').read_bytes())
    extras=json.loads((here/'frozen-mutations.json').read_bytes())
    comp=json.loads((here/'composition.json').read_bytes())
    ambiguous=next(x['prompt'] for x in baseline if x['ordinal']==3)
    return [r['prompt'] for r in baseline if r['amount'] is None]+[x['prompt'] for x in extras+comp if x['expected_cents'] is None]+[ambiguous]
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--publish',action='store_true');a=parser.parse_args()
    store=ram_admission_store();rows=gather(store)
    # Ordinary learning-side controls only for candidate choice and publication.
    # The historical cases and research mutations are reported independently.
    production=sorted({c['prompt'] for r in rows for c in r.get('checks',[]) if c.get('label')=='bundle-opposite'})
    selected,report=select(store,rows,production)
    if a.publish:report['publication']=publish(store,rows,production)
    model,errors=compile_model(store,selected)
    if model and not errors:
        reader=Reader(model);old=controls()
        report['external_developer_regression']=dict(total=len(old),deferred=sum(reader.read(q) is None for q in old))
    report['production_controls']=len(production)
    _save(here/('release.json' if a.publish else 'preflight.json'),report)
    print({k:v for k,v in report.items() if k not in ('accepted','withheld')});print('withheld',len(report['withheld']))
    for k,v in report['withheld'].items():print(k[:10],v[:2])
if __name__=='__main__':main()
