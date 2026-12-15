"""Rebuild the finite dictionary with no preexisting reader, using authenticated native teaching receipts."""
import os,sys,json,tempfile,shutil
from pathlib import Path
from hashlib import sha256
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_finite_teacher import teach
from moc_count_finite_relations import lookup
from moc_ram import RamAdmissions
from moc_count_scope_teacher import reviewed_rows
from moc_repeated_choices import CONTRACT
from moc_router_cycle import _save
from moc_connected_teacher import teacher_configuration
import socket
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
prior=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after');profile=Path.home()/'.local/state/anpm/pathways'
identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
g=next(r for r in prior.snapshot()[0] if r["contract"]==CONTRACT)
with tempfile.TemporaryDirectory() as t:
 s=RamAdmissions(Path(t))
 s.admit(CONTRACT,g["program"],g["provenance"],graph=g["graph"])
 assert s.lookup_execution(CONTRACT).get("numeric_qualified")
 for k in ('count-finite-language.v1','count-predicate-lexicon-v1'):
    dst=s.path/'count-scope-evidence'/k/identity;dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(profile/'count-scope-evidence'/k/identity,dst)
 res=teach(s,reviewed_rows(prior),[])
 new=json.loads((d.parents[1]/'evaluation/panel.json').read_bytes())['rows']
 q=next(x['prompt'] for x in new if x['id']=='J12')
 decision=lookup(s,q)
 _save(d/'portable-check.json',dict(teaching=res,bound=[decision[0].choices,decision[0].slots] if decision else None,before_reader=False))
 print(res,decision[0] if decision else None,flush=True)
