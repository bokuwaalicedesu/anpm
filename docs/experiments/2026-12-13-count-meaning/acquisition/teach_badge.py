import json,os,sys
from pathlib import Path
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_count_scope_teacher import job_item
from moc_count_correspondence import teach
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.environ.get("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
s=ram_admission_store();row=json.loads((d/'roles/H05.json').read_bytes())["examples"][0]
require_headroom();res=teach(s,job_item(s,row["prompt"]),row);_save(d/'badge-clarification.json',res)
print(res["decision"],res["reason"],[x["structured"] for x in res["native"]],flush=True)
