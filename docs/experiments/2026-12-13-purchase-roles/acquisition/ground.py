import json,sys
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[2]/'scripts'))
from moc_receipt_role_teacher import ground,transformed,_save
for p in sorted((d/'work').glob('*/observations.json')):
 r=json.loads(p.read_bytes())
 try:
    g=ground(r);_save(p.parent/'grounded.json',g);print(r['prompt'][:15],transformed(g,[5,2,3,36],True))
 except Exception as e:print(r['prompt'][:15],str(e))
