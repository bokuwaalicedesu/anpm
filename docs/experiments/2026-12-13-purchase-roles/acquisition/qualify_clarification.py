import json,os,shutil
from pathlib import Path
from moc_receipt_role_clarification import acquire
from moc_receipt_role_teacher import teacher_folder
from moc_admission import ram_admission_store
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=ram_admission_store()
for src in (Path(__file__).resolve().parent/'work').glob('*/referent-review.json'):
 d=src.parent;personal=teacher_folder(store)/d.name
 result=acquire(store,d,json.loads((d/'observations.json').read_bytes()),json.loads(src.read_bytes()))
 print(result or (d/'clarification-withheld.json').read_text(),flush=True)
 if result:shutil.copytree(d,personal,dirs_exist_ok=True)
