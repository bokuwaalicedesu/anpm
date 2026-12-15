"""Rebuild the finite dictionary with no preexisting reader, using authenticated native teaching receipts."""
import os,sys,json,tempfile,shutil
from pathlib import Path
from hashlib import sha256
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_finite_teacher import teach
from moc_count_sequence_teacher import teach as teach_sequences
from moc_count_sequence import lookup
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
 for k in ('count-finite-language.v1','count-predicate-lexicon-v1','count-sequence-language.v1'):
    dst=s.path/'count-scope-evidence'/k/identity;dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(profile/'count-scope-evidence'/k/identity,dst)
 res=teach(s,reviewed_rows(prior),[])
 study=json.loads((d.parents[1]/'evaluation/reserve/panel.json').read_bytes())['rows']
 seq=teach_sequences(s,reviewed_rows(prior),[])
 results=[]
 for r in study:
    v=lookup(s,r['prompt']);got=[v[0].choices,v[0].slots] if v else None
    results.append(dict(id=r['id'],operands=got))
 assert all(any(x['id']==name and x['operands']==correct for x in results) for name,correct in [('U03',[3,4]),('U04',[4,3])])
 assert all(x['operands'] is None for x in results if x['id'].startswith('Z'))
 _save(d/'sequence-rebuild.json',dict(finite=res,sequence=seq,before_readers=0,results=results))
 print(seq,results,flush=True)
