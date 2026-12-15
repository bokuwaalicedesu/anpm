"""Freeze one immutable deployment in an isolated copy of the personal execution store."""
from hashlib import sha256
import argparse,json,shutil
from pathlib import Path
from moc_admission import ram_admission_store
from moc_ram import RamAdmissions
from moc_purchase_roles import publish
from moc_router_cycle import _save
from qualify import gather
here=Path(__file__).resolve().parent;root=here.parents[3];store=ram_admission_store()
opts=argparse.ArgumentParser();opts.add_argument('--generation',type=int,required=True);version=opts.parse_args().generation;assert version in (1,2,3)
clone=Path.home()/'.cache/anpm/research/purchase-roles'/('intermediate-'+str(version))/'pathways'
if clone.exists():raise FileExistsError(clone)
clone.mkdir(parents=True)
for p in store.path.glob('*.apm'):shutil.copyfile(p,clone/p.name)
from moc_purchase_operator_lessons import folder as operator_folder
signed=operator_folder(store)/"qualified.json"
if signed.exists():
    dest=clone/signed.relative_to(store.path);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(signed,dest)
rows=gather(store);controls=sorted({obs["prompt"] for r in rows for obs in r.get("checks",[]) if obs.get("label")=="bundle-opposite"})
candidate=RamAdmissions(clone);result=publish(candidate,rows,controls)
assert result['decision']=='admitted',result
again=publish(candidate,rows,controls)
assert again['decision']=='verified' and again['generation']==result['generation'],again
reader_files=['moc_purchase_roles','moc_purchase_fact_chart','moc_receipt_role_clarification','moc_receipt_equation','moc_receipt_algebra','moc_client']
code={name:sha256((root/'scripts'/(name+'.py')).read_bytes()).hexdigest() for name in reader_files}
report=dict(clone=str(clone),frozen_utc=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
            source_ids=[r['source_id'] for r in rows],sources=len(rows),controls=controls,code_sha256=code,publication=result,recheck=again)
_save(here/('intermediate'+str(version)+'.json'),report)
print(str(clone),result,again)
