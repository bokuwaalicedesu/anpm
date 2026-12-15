"""Build an in-memory predicate reader. Does not admit anything or contact a teacher."""
import argparse,json
from pathlib import Path
from develop import data
from moc_count_predicate_store import Reader,prepare,grade
here=Path(__file__).resolve().parent
cli=argparse.ArgumentParser();cli.add_argument('--controls',type=Path);cli.add_argument('--output',type=Path,default=here/'dry-run.json');args=cli.parse_args()
rows,hints,lex,cases=data()
veto=[{**r,'qualified':r.get('qualified', r.get('policy')=='count')} for r in cases]
if args.controls:
    custom=json.loads(args.controls.read_bytes())
    if isinstance(custom,dict):custom=custom.get('rows',custom.get('examples',custom.get('cases')))
    for row in custom:
        if 'qualified' not in row:raise ValueError('Each control must specify qualification.')
        veto.append(row)
model,audit=prepare(rows,hints,lex,veto)
args.output.write_text(json.dumps(audit,indent=2)+'\n')
(here/'candidate.json').write_text(json.dumps(model,sort_keys=True)+'\n')
print({k:v if not isinstance(v,list) else len(v) for k,v in audit.items()});print(audit['errors'])
