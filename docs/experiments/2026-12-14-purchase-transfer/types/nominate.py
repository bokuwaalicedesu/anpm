"""Compile the same signed G3 role evidence with both teacher and network disabled."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch
from moc_purchase_roles import _latest,contract_id,decode,key,publish,snapshot_extensions
from moc_purchase_types import acquire
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_training_supervisor import supervise

ROOT=Path(__file__).resolve().parent
PERSONAL=Path.home()/'.local/state/anpm/pathways'
G3=json.loads((ROOT.parent/'teaching/linked.json').read_bytes())
ORIGINAL=Path(G3["candidate"])
CACHE=ORIGINAL.parent.parent/"types"

def digest(data):
    return sha256(data).hexdigest()

def fingerprints():
    return {str(p):digest(p.read_bytes()) for p in sorted(Path('scripts').glob('moc_purchase*.py'))}

def identity(store):
    gen,raw=_latest(store)
    return gen,digest(raw.encode())

def work(target,nomination):
    store=RamAdmissions(target)
    previous=target/"purchase-role-evidence"/"qualification-3.json"
    if nomination and identity(store)==(4,nomination["hash"]):
        return {"decision":"already activated","hash":nomination["hash"]}
    assert identity(store)==(3,G3["hash"])
    assert digest(previous.read_bytes())==G3["qualification_sha256"]
    ledger=json.loads(previous.read_bytes())
    candidate=None
    with patch("socket.socket.connect",side_effect=AssertionError("All networking disabled")), \
         patch("moc_connected_teacher._complete",side_effect=AssertionError("Teacher disconnected")):
        ext=snapshot_extensions(store)
        typed=acquire(store,ledger["rows"],ext["semantics"])
        assert typed is not None, "Expected the locally verified ancestry bank."
        if nomination:
            candidate=decode(_latest(RamAdmissions(Path(nomination["candidate"])))[1]).model
            assert candidate["buyer_types"]==typed
            assert all(candidate.get(k)==v for k,v in ext.items())
        result=publish(store,ledger["rows"],ledger["controls"])
        assert result["decision"]=="admitted",result
        generation,active=identity(store)
        assert generation==4
        report=dict(candidate=str(target),generation=generation,hash=active,qualification=result,
                    base=G3["hash"],membership_sha256=typed["evidence"],code=fingerprints(),
                    binary_sha256=digest((target/(contract_id(key(generation))+".apm")).read_bytes()),
                    proof_sha256=digest((target/"purchase-role-evidence"/"qualification-4.json").read_bytes()),
                    classes=[{"root":t["root"],"name":t["name"],"members":len(t["nouns"].split())} for t in typed["classes"]])
        if nomination:
            assert all(report[k]==nomination[k] for k in ("hash","generation","proof_sha256"))
        return report

def main(mode,label):
    assert mode in ("nominate","activate") and label.replace("-","").isalnum()
    if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        return supervise([sys.executable,__file__,mode,label],ROOT/(mode+"-"+label+"-ram.json"))
    nomination_file=ROOT/(label+".json")
    if mode=="nominate":
        assert not nomination_file.exists()
        target=CACHE/label
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copytree(ORIGINAL,target)
        report=work(target,None)
        shutil.copyfile(target/(contract_id(key(4))+".apm"),ROOT/(label+".apm"))
        _save(nomination_file, report)
    else:
        nomination=json.loads(nomination_file.read_bytes())
        assert fingerprints()==nomination["code"]
        report=work(PERSONAL,nomination)
        if report.get("decision")!="already activated":
            _save(ROOT/(label+"-activation.json"),report)
    print(report['hash'],report.get("qualification"))
    return 0

if __name__=="__main__":
    raise SystemExit(main(*sys.argv[1:]))
