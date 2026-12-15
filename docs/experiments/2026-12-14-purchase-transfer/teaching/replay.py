"""Publish the observed source proofs simultaneously in a shadow or explicitly activated store."""
import os,json,shutil,sys
from pathlib import Path
from unittest.mock import patch
from coach import BASE, CACHE, D, G2, identity, digest, item
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_router_cycle import _save
from moc_receipt_role_teacher import qualify
from moc_purchase_roles import key,contract_id,lookup

def package():
    scripts=D.parents[3]/'scripts'
    files=[*scripts.glob("moc_purchase*.py"),*scripts.glob("moc_receipt_role*.py"),
           scripts/"moc_client.py",D/"coach.py",D/"replay.py",D/"inputs.json"]
    files+=list(D.glob("*/summary.json"))
    return {str(p.relative_to(scripts.parent)):digest(p) for p in sorted(files)}

def run(store):
    assert identity(store)==(2,G2)
    sig=store.path/'purchase-role-evidence/qualification-2.json'
    assert digest(sig)==digest(CACHE/'g2/purchase-role-evidence/qualification-2.json')
    work={};pending=[]
    for name in json.loads((D/'inputs.json').read_bytes()):
        directory=D/name
        info=json.loads((directory/'summary.json').read_bytes())
        assert digest(directory/'foreground.json')==info['foreground']
        work[name]=item(json.loads((directory/'foreground.json').read_bytes()))
        for rel,h in sorted(info['changed'].items()):
            p=Path(rel)
            assert not p.is_absolute() and '..' not in p.parts and p.suffix=='.json'
            src=directory/'delta'/rel
            assert digest(src)==h
            if len(p.parts)==2:continue  # independent generation 3 is not imported
            assert p.parts[0] in ('purchase-role-evidence','purchase-role-evidence-v1')
            assert info['source_id'] in p.parts
            target=store.path/rel
            if target.exists():assert digest(target)==h
            else:pending.append((target,src))
    for target,src in sorted(pending,key=lambda pair:pair[0].name=="qualified.json"):
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as f:f.write(src.read_bytes())
    # Any missing cached proof fails the rebuild closed. No teacher call is authorized.
    with patch("moc_connected_teacher._complete",side_effect=AssertionError("Native API disabled")), \
         patch("socket.socket.connect",side_effect=AssertionError("API network disabled")):
        result=qualify(work['X5'],store,'basic_economics')
    gen,sha=identity(store)
    assert gen==3 and result and result['decision']=='admitted'
    binary=store.path/(contract_id(key(gen))+'.apm')
    folder=store.path/'purchase-role-evidence'
    proof=folder/'qualification-3.json'
    return dict(candidate=str(store.path),qualification=result,generation=gen,hash=sha,
                binary_sha256=digest(binary),qualification_sha256=digest(proof),code=package(),
                source_lookup={name:lookup(store,row['prompt']) for name,row in work.items()})

def main(mode,label):
    assert label.replace('-','').isalnum() and label not in ('g2','P05','P07','X5','X6')
    assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
    require_headroom()
    report=D/(label+'.json')
    if mode=='nominate':
        assert not report.exists()
        target=CACHE/label
        shutil.copytree(CACHE/'g2',target)
        result=run(RamAdmissions(target))
        shutil.copyfile(target/(contract_id(key(3))+'.apm'),D/(label+'.apm'))
        _save(report,result)
    elif mode=='activate':
        nomination=json.loads(report.read_bytes())
        assert nomination['code']==package()
        # Verify that the personal teaching evidence still matches the complete baseline.
        for bank in ('purchase-role-evidence','purchase-role-evidence-v1'):
            def catalog(root):
                return {str(f.relative_to(root)):digest(f) for f in (root/bank).rglob("*.json")}
            assert catalog(CACHE/'g2')==catalog(BASE)
        result=run(RamAdmissions(BASE))
        for field in ('hash','generation','qualification_sha256'):
            assert result[field]==nomination[field],field
        _save(D/(label+'-activation.json'),result)
    else:raise SystemExit("Use nominate LABEL or activate LABEL")
    print(result['hash'],result['qualification'])

if __name__=='__main__':main(*sys.argv[1:])
