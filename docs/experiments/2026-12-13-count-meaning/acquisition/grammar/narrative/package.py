"""Seed the personal teacher receipt directory with the already recorded native requests."""
from pathlib import Path
from hashlib import sha256
import json,sys,shutil
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[5]/'scripts'))
from moc_connected_teacher import teacher_configuration
from moc_admission import ram_admission_store
from moc_count_narrative_teacher import VERSION
teacher=teacher_configuration();identity=sha256(json.dumps(teacher,sort_keys=True).encode()).hexdigest()
folder=ram_admission_store().path/'count-scope-evidence'/VERSION/identity
for f in [*d.glob('atoms/*.json'),*d.glob('authored/*/*.json')]:
 if f.name in ('reviewed.json','report.json','restriction.json','restricted.json'):continue
 dest=folder/f.relative_to(d);dest.parent.mkdir(parents=True,exist_ok=True)
 if dest.exists():assert dest.read_bytes()==f.read_bytes()
 else:shutil.copyfile(f,dest)
print(folder)
