from pathlib import Path
from moc_count_meaning_curriculum import VERSION, acquire
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from inkling import save_report
import json
here=Path(__file__).resolve().parent
folder=Path.home()/'.local/state/anpm/pathways/count-scope-evidence'/VERSION/contract_id(teacher_configuration())
rows=acquire(folder)
res=json.loads((folder/'curriculum.json').read_bytes())
save_report(here/'curriculum.json',{**res,'native_ledger':str(folder)})
print('Qualified',len(rows),'of',2*len(res['decisions']))
