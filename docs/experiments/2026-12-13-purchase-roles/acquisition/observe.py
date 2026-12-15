import sys,json,os
from pathlib import Path
from hashlib import sha256
d=Path(__file__).resolve().parent;root=d.parents[2];sys.path.insert(0,str(root/'scripts'))
from moc_receipt_role_teacher import observation
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
source=d.parents[1]/'2026-12-13-count-meaning/phase3/unit-price/independent/panel.json'
rows=[r for r in json.loads(source.read_bytes()) if r['amount'] is not None]
for r in rows:
 p=r['prompt'];sig=sha256(p.encode()).hexdigest();out=observation(d/'work'/sig,p);print(r['ordinal'],out['ports'],out['policy'],out['cents'],flush=True)
