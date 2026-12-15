from pathlib import Path
import json
from inkling import save_report
from moc_count_set_language import teach_system as refresh
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
rows=reviewed_rows(store)
cal=[]
for f in sorted((store.path/"count-scope-evidence"/"calibration").glob("*.json")):
    cal.extend(json.loads(f.read_bytes()))
r=refresh(store,rows,cal)
print(r)
save_report(Path(__file__).with_name("system-qualification.json"),r)
