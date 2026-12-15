from pathlib import Path
from hashlib import sha256
import json,os
from moc_count_scope_teacher import job_item,VERSION
from moc_count_order_referee import review
from moc_admission import ram_admission_store
from inkling import save_report
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
here=Path(__file__).resolve().parent
store=ram_admission_store()
for file in here.glob('J*.json'):
    if not (len(file.stem)==3 and file.stem[1:].isdigit()):continue
    evt=json.loads(file.read_bytes());q=evt['source'];rec=review(store,job_item(store,q),evt)
    if not rec['order_referee_ids']:continue
    save_report(here/'reviewed'/file.name,rec)
    save_report(store.path/'count-scope-evidence'/VERSION/(sha256(q.encode()).hexdigest()+'-final.json'),rec)
    print(file.stem,rec['examples'][0]['qualified'],rec['examples'][0].get('order_intervention'))
