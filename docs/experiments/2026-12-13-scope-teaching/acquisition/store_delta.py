"""Compare freshly opened copies of two checkpoints using the same memory accounting."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_admission import ram_admission_store

def profile(path):
    with TemporaryDirectory() as root:
        copy=shutil.copytree(path,Path(root)/"pathways")
        store=ram_admission_store(copy)
        rows,memory=store.snapshot(include_evidence=False)
        checkpoints={p.name:{"bytes":p.stat().st_size,"sha256":sha256(p.read_bytes()).hexdigest()}
                     for p in sorted(copy.glob("*.apm"))}
        return {"memory":memory,"checkpoints":checkpoints,
                "quantity_records":[r for r in rows if r.get("context",r.get("contract",{})).get("domain")=="quantity_reference"]}

if __name__=="__main__":
    before,after,report=map(Path,sys.argv[1:])
    original,current=profile(before),profile(after)
    x,y=original["checkpoints"],current["checkpoints"]
    save_report(report,dict(before=original,after=current,added={k:y[k] for k in y.keys()-x.keys()},
                 changed=[k for k in x.keys()&y.keys() if x[k]!=y[k]],missing=sorted(x.keys()-y.keys())))
