import os
from pathlib import Path
from moc_count_operand_topics import acquire,VERSION
from moc_context_links import contract_id
from moc_connected_teacher import teacher_configuration
from inkling import save_report
import json
here=Path(__file__).resolve().parent
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
root=Path.home()/'.local/state/anpm/pathways/count-scope-evidence'/VERSION/contract_id(teacher_configuration())
rows=acquire(root)
save_report(here/'concrete-nouns.json',json.loads((root/'decisions.json').read_bytes()))
print(len(rows),'qualified',flush=True)
