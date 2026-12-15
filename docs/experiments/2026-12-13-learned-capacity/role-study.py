import json
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_capacity_lesson import bind
from moc_capacity_wording import candidate

root=Path(__file__).parent
panel=json.loads((root/"role-panel.json").read_bytes())
dest=Path(sys.argv[1])
dest.mkdir(exist_ok=False)
path=dest/"store"
path.mkdir()
contract=candidate(panel["teaching"]).bound(True).contract_id+".apm"
shutil.copy2(Path(sys.argv[2])/contract,path/contract)
store=ram_admission_store(path)
os.environ.update(ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off")
def ask(q):return ask_moc(q,admissions_path=store,grounded=True,save=False,general_max_tokens=1400)
def write(name,x):(dest/name).write_text(json.dumps(x,indent=2,ensure_ascii=False))
row=ask(panel["teaching"])
write("ordinary.json",row)
print(row["admission"],flush=True)
assert row["admission"]["decision"]=="admitted"
changed=[]
with patch("moc_client.native_control",side_effect=AssertionError("Unexpected teacher use")):
    for q,expected in panel["changed"]:
        r=ask(q)
        changed.append(dict(expected=expected,run=r))
        write("changed.json",changed)
        assert r["capacity_comparison"]["result"]==expected and r["capacity_wording"]["claim"]=="verified"
        assert not r["foreground_teacher_calls"] and r['route']=='moc'
print('changed',len(changed),flush=True)
class Reached(Exception):pass
guards=[]
with patch("moc_client.native_control",side_effect=Reached):
    for q in panel["scope"]:
        try:
            r=ask(q)
            guards.append([q,False])
        except Reached:guards.append([q,True])
write("guards.json",guards)
print('guards',sum(row[1] for row in guards),'/',len(guards),flush=True)
assert all(x[1] for x in guards)
