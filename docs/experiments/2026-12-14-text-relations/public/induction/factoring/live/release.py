"""Activate only the bounded rate-clause certificate after confirming the frozen prerequisities."""
import os,sys,hashlib,shutil
from pathlib import Path
from unittest.mock import patch
from inkling import save_report
from validate import SHADOW
import moc_rate_composition as c
from moc_ram import RamAdmissions

HERE=Path(__file__).resolve().parent
PERSONAL=Path.home()/".local/state/anpm/pathways"

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def files(base):
    return {str(p.relative_to(base)):sha(p) for pattern in ["*.apm","context-links/*.acl"]
            for p in sorted(base.glob(pattern))}

def main(mode):
    assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
    assert mode in ("nomination","activation")
    dst=HERE/(mode+".json")
    assert not dst.exists()
    target=PERSONAL if mode=="activation" else SHADOW
    store=RamAdmissions(target)
    start=files(target)
    signature=sha(Path(c.__file__))
    required=c.read(HERE.parents[1]/"nomination.json")["diff"]
    required.update(c.read(HERE.parents[1]/"coaching/nomination.json")["diff"])
    assert required.items()<=start.items()
    if mode=="activation":
        prior=c.read(HERE/"nomination.json")
        assert signature==prior["code_sha256"] and c.read(HERE/"checks.json")["correct"]==72
        for p in (HERE/"evidence").glob("*/*.json"):
            f=target/c.VERSION/p.relative_to(HERE/"evidence")
            f.parent.mkdir(parents=True,exist_ok=True)
            if not f.exists():shutil.copy2(p,f)
            assert sha(f)==sha(p)
    before=store.measure()
    with patch("moc_three_port_teacher.request_teacher",side_effect=AssertionError("Unexpected teacher")):
        approval=c.publish(store)
    assert approval["decision"]=="admitted"
    full=files(target)
    assert start.items()<=full.items()
    diff={k:v for k,v in full.items() if k not in start}
    assert len(diff)==3 and sum(k.endswith(".apm") for k in diff)==1
    if mode=="activation":assert diff==prior["diff"]
    else:shutil.copytree(target/c.VERSION,HERE/"evidence")
    after=RamAdmissions(target).measure()
    summary=dict(store=str(target),before=before,after=after,code_sha256=signature,required=required,
                 diff=diff,approval=approval,pre=start,additional_teacher_calls=0)
    save_report(dst,summary)
    print(mode,approval["certificate_bytes"],after["resident_bytes"]-before["resident_bytes"])
if __name__=="__main__":main(sys.argv[1])
