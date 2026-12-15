"""Compare candidates on development only, then optionally publish the qualified generation."""
import argparse,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope import ScopeModel,_model,_model_bytes,lexical_qualification,publish
from moc_count_scope_classifier import LexicalScope,build
from moc_count_scope_teacher import _receipt_role_records
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
from hashlib import sha256

def inputs():
    d=HERE.parent/'2026-12-13-choice-role-teaching/evaluation'
    training=[]
    for file in sorted((HERE/'admissible').glob('*.json')):
        corrected=HERE/'equivalence'/file.name
        record=json.loads((corrected if corrected.is_file() else file).read_bytes())
        for r in record['examples']:
            training.append({**r,"source_group":sha256(record['source'].encode()).hexdigest()})
    controls=[]; dev=[]
    for path in (d/'panel.json',d/'reserve/panel.json'):
        for r in json.loads(path.read_bytes())['rows']:
            if r['id'][0] in 'GB' or r['group']=='Original controls':
                controls.append(dict(label_id=r['id'],prompt=r['prompt'],qualified=False,annotation={}))
            if r['id'][0] in 'FR':
                dev.append(dict(label_id=r['id'],prompt=r['prompt'],qualified=True,annotation=r))
    val=[dict(label_id=r['id'],prompt=r['prompt'],qualified=r['qualified'],annotation=r)
         for r in json.loads((HERE/'development-boundaries.json').read_bytes())]
    return training,controls,dev,val

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--publish',action='store_true');p.add_argument('--out',default='development.json');args=p.parse_args()
    require_headroom()
    store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
    rows,controls,dev,v=inputs()
    guards=json.loads((HERE/'guard-language/qualified-v3.json').read_bytes())
    history=_receipt_role_records(store)
    selected,evidence=lexical_qualification(rows,guards,history,v+controls)
    sem=ScopeModel(_model(rows))
    lex=LexicalScope(selected or build(rows,guards,history))
    scope=[]
    for caselist,name in ((controls,'prior_controls'),(dev,'trained_source'),(v,'development_only')):
        for r in caselist:
            exact=sem.predict(r['prompt']); general=lex.predict(r['prompt'])
            def display(f): return None if not f else [f[0].choices,f[0].slots]
            scope.append({"id":r['label_id'],"group":name,"wanted":[r['annotation'].get('choices'),r['annotation'].get('slots')] if r['qualified'] else None,
                          "strict":display(exact),"lexical":display(general)})
    info={"rows":len(rows),"qualified_rows":sum(r['qualified'] for r in rows),"scope":scope,
          "native_role_sources":len(history),"lexical":evidence}
    if args.publish:
        validation=v+controls
        name=sha256(json.dumps(validation,sort_keys=True).encode()).hexdigest()
        calibration=store.path/"count-scope-evidence"/"calibration"
        calibration.mkdir(exist_ok=True,parents=True)
        _save(calibration/(name+".json"),validation)
        info['publication']=publish(store,rows,validation=v+controls,hints=guards,role_records=history,cardinals=json.loads((HERE/"cardinal.json").read_bytes()))
    _save(HERE/args.out,info)
    print({k:v for k,v in info.items() if k!='scope'})
    for name in ('prior_controls','trained_source','development_only'):
        print(name,[(x['id'],x['strict'],x['lexical']) for x in scope if x['group']==name and (x['strict'] or x['lexical'])])
