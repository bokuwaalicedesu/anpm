import json,sys,os
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_finite_relations import admit,match
from moc_count_scope_teacher import reviewed_rows,VERSION
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
s=ram_admission_store();rows=reviewed_rows(s);cal=[]
for f in (s.path/'count-scope-evidence/calibration').glob('*.json'):cal.extend(json.loads(f.read_bytes()))
extra=json.loads((d.parents[1]/'verification/constraints/veto.json').read_bytes())
params=json.loads((d/'finite-model.json').read_bytes())
for x in extra:
    prompt=x.get('prompt',x.get('q'))
    assert isinstance(prompt,str),x
    cal.append(dict(prompt=prompt,qualified=False))
for t in json.loads((d/'finite-audit.json').read_bytes()):
    if t['pair']:assert t['pair']==t['expected'],t
out=admit(s,params,rows,cal)
_save(d/'finite-publication.json',dict(result=out,constraints=len(extra),calibration=len(cal),records=len(rows)))
print(out,len(cal),'calibration cases')
