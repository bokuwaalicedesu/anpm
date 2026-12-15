import json,os
from pathlib import Path
from moc_receipt_role_teacher import nominated,teacher_folder
from moc_router_cycle import _save
from moc_admission import ram_admission_store
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
d=Path(__file__).resolve().parent;store=ram_admission_store();out=[]
for f in sorted((d/'work').glob('*/observations.json')):
 x=json.loads(f.read_bytes());hit=nominated(f.parent,x['prompt'])
 out.append(dict(source=x['source_id'],hit=hit))
 _save(d/'nominations.json',out)
 for record in f.parent.glob('nominate-*.json'):
    _save(teacher_folder(store)/x['source_id']/record.name,json.loads(record.read_bytes()))
print(out,flush=True)
