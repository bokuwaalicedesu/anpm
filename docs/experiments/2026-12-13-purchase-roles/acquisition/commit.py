from pathlib import Path
import os,sys,json,shutil
from hashlib import sha256
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[2]/'scripts'))
from moc_receipt_role_teacher import _save,finalize
from moc_connected_teacher import teacher_configuration
from moc_admission import ram_admission_store
s=ram_admission_store()
who=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
for p in sorted((d/'work').glob('*/relationship-checks.json')):
 f=p.parent;r=json.loads((f/'observations.json').read_bytes())
 try:
    record=finalize(r,json.loads(p.read_bytes()),s);_save(d/(r['source_id']+'.json'),record)
    personal=s.path/'purchase-role-evidence-v1'/who/r['source_id']
    personal.mkdir(parents=True,exist_ok=True)
    for src in f.glob('*.json'):
        dest=personal/src.name
        if dest.exists():assert dest.read_bytes()==src.read_bytes()
        else:shutil.copyfile(src,dest)
    _save(personal/'qualified.json',record)
    print(r['source_id'][:8],record['graph_ports'],flush=True)
 except ValueError as e:print(r['source_id'][:8],str(e))
