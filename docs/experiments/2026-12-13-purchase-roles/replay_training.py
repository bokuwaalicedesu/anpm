"""Collect production background evidence without admitting or scoring a candidate."""
from pathlib import Path
import json
import sys
from inkling import save_report
from moc_ram import RamAdmissions
from moc_receipt_role_teacher import teacher_folder
from moc_purchase_curriculum import training_rows
here=Path(__file__).resolve().parent
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
seeds=[json.loads(f.read_bytes()) for f in sorted(teacher_folder(store).glob('*/qualified.json'))]
rows=training_rows(store,seeds)
save_report(here/(sys.argv[1]+'-sources.json'),dict(input_seeds=[r['source_id'] for r in seeds],qualified_rows=[r['source_id'] for r in rows]))
print(len(seeds),len(rows),'input and qualified examples')
