import os,sys,json
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[2]/'scripts'))
from moc_receipt_role_teacher import ground,check_relationships,dissent,_save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
for p in sorted((d/'work').glob('*/observations.json')):
 o=json.loads(p.read_bytes());folder=p.parent
 if o['cents'] is None:
    v=dissent(folder,o['prompt'],o['ports']);_save(folder/'referent-review.json',v);print('Disputed:',v['judgment'],v['answer'][-130:],flush=True)
 else:
    row=ground(o);checks=check_relationships(row,folder)
    print(o['prompt'][:18],[(x['label'],x['actual'],x['expected']) for x in checks],flush=True)
