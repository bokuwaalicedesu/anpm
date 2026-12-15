"""Preserve original judgments; enforce the unasserted-alternative invariant on durable source evidence."""
import os,sys,json,hashlib
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/"scripts"))
from moc_admission import ram_admission_store
from moc_count_scope import enforce_asserted_scope
from moc_count_scope_teacher import VERSION
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=ram_admission_store();repairs=[]
for p in sorted((store.path/"count-scope-evidence"/VERSION).glob("*-final.json")):
    r=json.loads(p.read_bytes());changes=[]
    for i,row in enumerate(r["examples"]):
        fixed=enforce_asserted_scope(row)
        if row.get("qualified") and not fixed.get("qualified"):
            changes.append({"i":i,"prompt":row["prompt"],"evidence":row.get("label_id")})
    if not changes:continue
    require_headroom()
    old=hashlib.sha256(p.read_bytes()).hexdigest()
    _save(d/"unasserted-history"/(old+".json"),r)
    r["examples"]=[enforce_asserted_scope(x) for x in r["examples"]]
    _save(p,r);repairs.append(dict(receipt=p.name,old_hash=old,changes=changes))
_save(d/"unasserted-repair.json",repairs)
print([(x["receipt"],x["changes"]) for x in repairs])
