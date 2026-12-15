"""Compare warm native bypass and ordinary offline chat. Never write to the personal store."""
from pathlib import Path
from hashlib import sha256
import json
import os
import sys

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parents[1]/"2026-12-14-purchase-relations"/"evaluation"))
from timing import native,local
from inkling import save_report
from moc_training_supervisor import supervise
from moc_purchase_roles import key,contract_id

path=Path.home()/".local/state/anpm/pathways"
release=json.loads((D.parent/"final-coaching/automatic-activation.json").read_bytes())
expected=release["binary_sha256"]
file=path/(contract_id(key(6))+".apm")
assert sha256(file.read_bytes()).hexdigest()==expected
route=sys.argv[1]
# The supervisor remains in the parent network namespace for both arms.
if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    prefix=[]
    if route=="offline":
        os.environ["PARENT_NET"]=os.readlink("/proc/self/ns/net")
        prefix=["unshare","-Urn","--"]
    raise SystemExit(supervise([*prefix,sys.executable,__file__,route],D/(route+"-ram.json")))
assert route in ("offline","inkling")
sources=json.loads((D.parent/"teaching/inputs.json").read_bytes())
targets={"X5":1600,"X6":1000}
for label,cents in targets.items():
    dest=D/(label+"-"+route+".json")
    assert not dest.exists()
    evidence=dict(case=dict(id=label,prompt=sources[label]),target_cents=cents,
                  generation=6,checkpoint_sha256=expected)
    rows=native(dest,evidence) if route=="inkling" else local(dest,evidence,str(path))
    print(label,[(v["label"],round(v["wall_ms"],3)) for v in rows])
assert sha256(file.read_bytes()).hexdigest()==expected
