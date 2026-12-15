import json,os
from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_equivalence import teach
from moc_count_scope_teacher import job_item
from inkling import save_report
if os.environ.get('ANPM_RAM_SUPERVISOR_PID')!=str(os.getppid()):
    raise RuntimeError('RAM supervision required')
here=Path(__file__).resolve().parent
q=json.loads((here/'lessons/H08.json').read_bytes())['source']
store=ram_admission_store()
result=teach(store,job_item(store,q))
save_report(here/'H08-clarification.json',result)
print(result['decision'],result['reason'],result.get('proposal'))
