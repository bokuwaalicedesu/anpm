from pathlib import Path
import json
from moc_purchase_actors import annotated
from moc_ram import RamAdmissions
from inkling import save_report
d=Path(__file__).resolve().parent
rows=[json.loads(p.read_bytes()) for p in sorted((d/'acquisition').glob('?'*64+'.json'))]
result=annotated(RamAdmissions(Path.home()/'.local/state/anpm/pathways'),rows)
save_report(d/'buyer-lessons.json',result)
print(sum(bool(r.get('actors')) for r in result),'qualified actor references')
