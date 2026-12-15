"""Augment newly qualified fallbacks using the same production teaching functions."""
import json
import sys
from pathlib import Path
from moc_purchase_actors import annotated
from moc_purchase_curriculum import paraphrases
from moc_receipt_role_teacher import teacher_folder
from moc_ram import RamAdmissions
from inkling import save_report

here=Path(__file__).resolve().parent
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
allowed={r['prompt'] for r in json.loads((here/'observed.json').read_bytes())}
rows=[json.loads(p.read_bytes()) for p in sorted(teacher_folder(store).glob('*/qualified.json'))]
rows=[r for r in rows if r['prompt'] in allowed]
print('Qualified new parent sources',len(rows),flush=True)
actors=annotated(store,rows)
children=paraphrases(store,rows)
save_report(here/('expanded-'+sys.argv[1]+'.json'),dict(parents=[r['source_id'] for r in rows],buyer_references=sum(bool(r.get('actors')) for r in actors),new_qualified=[r['source_id'] for r in children]))
