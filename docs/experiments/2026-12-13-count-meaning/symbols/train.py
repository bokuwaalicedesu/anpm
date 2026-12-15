from pathlib import Path
import json,os
from moc_count_scope_teacher import job_item
from moc_count_symbol_lists import teach
from moc_admission import ram_admission_store
from inkling import save_report
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
here=Path(__file__).resolve().parent
q=next(r['prompt'] for r in json.loads((here.parent/'evaluation/reserve/panel.json').read_bytes())['rows'] if r['id']=='U01')
store=ram_admission_store()
r=teach(store,job_item(store,q))
save_report(here/'coached-U01.json',r)
print(r and r['decision'],r and r['reason'])
