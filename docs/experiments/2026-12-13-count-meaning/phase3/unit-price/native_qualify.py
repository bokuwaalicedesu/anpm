from pathlib import Path
from hashlib import sha256
import os,sys,shutil,json
from time import perf_counter
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_connected_teacher import teacher_configuration
from moc_receipt_equation import qualify
from moc_ram import RamAdmissions
from moc_router_cycle import _save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
r=json.loads((d.parent/'113-120/batch/row-117.json').read_bytes());s=RamAdmissions(d/os.getenv('QUALIFY_STORE','release-store'))
i=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest();folder=s.path/'receipt-equation-evidence'/i/sha256(r['prompt'].encode()).hexdigest()
folder.mkdir(exist_ok=True,parents=True)
for f in (d/'native').glob('*.json'):
 dest=folder/f.name
 if not dest.exists():shutil.copyfile(f,dest)
goal=folder/'goal-native';goal.mkdir(exist_ok=True)
if not (goal/'author.json').exists():shutil.copyfile(d/'goal-native/author.json',goal/'author.json')
start=perf_counter();out=qualify(r['review'],s,'integer_expression');out['ms']=(perf_counter()-start)*1000
_save(d/('isolated-release.json' if not os.getenv('QUALIFY_STORE') else 'targeted-release.json'),out);print(out,flush=True)
