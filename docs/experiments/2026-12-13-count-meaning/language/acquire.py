from pathlib import Path
import json
from collections import Counter
from moc_count_meaning_examples import VERSION, train
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from inkling import save_report

here=Path(__file__).resolve().parent
target=Path.home()/'.local/state/anpm/pathways/count-scope-evidence/meaning-examples'/contract_id(teacher_configuration())/VERSION
rows=train(target)
result=json.loads((target/'checked.json').read_bytes()); result['ledger']=str(target)
save_report(here/(VERSION+'.json'),result)
print(Counter(row['guard'] for row in rows),len(result['statements']),len(result['withheld']))
