"""Merge only the signed, source-specific purchase evidence into a fresh G5 copy."""
from pathlib import Path
import json
import os
import shutil
import sys
from unittest.mock import patch

from coach import BASE,CACHE,D,G5,PRE,identity,digest,item
from moc_purchase_roles import lookup,contract_id,key
from moc_receipt_role_teacher import qualify
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_training_supervisor import supervise

baseline=Path(PRE["candidate"])


def fingerprints():
    modules=Path('scripts')
    files=[*modules.glob("moc_purchase*.py"),*modules.glob("moc_receipt_role*.py")]
    return {str(p):digest(p) for p in sorted(files)}


def source_rows(store):
    work={}
    changes=[]
    for name in json.loads((D/'inputs.json').read_bytes()):
        source=D/name
        info=json.loads((source/'summary.json').read_bytes())
        assert info['foreground']==digest(source/'foreground.json')
        work[name]=item(json.loads((source/'foreground.json').read_bytes()))
        for path,expected in info['changed'].items():
            rel=Path(path)
            assert not rel.is_absolute() and '..' not in rel.parts
            src=source/'delta'/rel
            assert src.suffix==".json" and digest(src)==expected
            if info["source_id"] not in rel.parts:
                # Do not install a generation or membership table compiled
                # from any single coaching case.
                continue
            assert rel.parts[0] in ('purchase-role-evidence','purchase-role-evidence-v1')
            dest=store.path/rel
            if dest.is_file():assert digest(dest)==expected
            else:changes.append((dest,src))
    for dest,src in sorted(changes,key=lambda pair:pair[0].name=="qualified.json"):
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as file:
            file.write(src.read_bytes())
    return work


def work(root):
    store=RamAdmissions(root)
    assert identity(store)==(5,G5)
    assert digest(root/'purchase-role-evidence/qualification-5.json')==PRE['proof_sha256']
    with patch('socket.socket.connect',side_effect=AssertionError('Network disabled')), \
         patch('moc_connected_teacher._complete',side_effect=AssertionError('Teacher disconnected')):
        sources=source_rows(store)
        result=qualify(sources["L01"],store,"basic_economics")
        assert result and result['decision']=='admitted',result
        generation,payload=identity(store)
        assert generation==6
        answers={k:lookup(store,r["prompt"]) for k,r in sources.items()}
    return dict(candidate=str(root),generation=generation,hash=payload,code=fingerprints(),
                binary_sha256=digest(root/(contract_id(key(generation))+".apm")),
                proof_sha256=digest(root/'purchase-role-evidence/qualification-6.json'),
                qualification=result,sources=answers)


def main(mode,label):
    assert mode in ("nominate","activate") and label.replace('-','').isalnum()
    if os.getenv('ANPM_RAM_SUPERVISOR_PID')!=str(os.getppid()):
        return supervise([sys.executable,__file__,mode,label],D/f'{mode}-{label}-ram.json')
    report_file=D/(label+'.json')
    if mode=='nominate':
        assert not report_file.exists()
        target=CACHE/label
        shutil.copytree(baseline,target)
        report=work(target)
        shutil.copyfile(target/(contract_id(key(6))+".apm"),D/(label+".apm"))
        _save(report_file,report)
    else:
        nomination=json.loads(report_file.read_bytes())
        assert nomination['code']==fingerprints()
        active=identity(RamAdmissions(BASE))
        if active==(6,nomination['hash']):
            print("Already active",active)
            return 0
        def catalog(root):
            return {str(p.relative_to(root)):digest(p) for bank in
                    ('purchase-role-evidence','purchase-role-evidence-v1')
                    for p in (root/bank).rglob("*.json")}
        assert catalog(baseline)==catalog(BASE),"Different evidence at activation"
        report=work(BASE)
        assert all(report[k]==nomination[k] for k in ('hash','generation','proof_sha256'))
        _save(D/(label+'-activation.json'),report)
    print(report["hash"],report["qualification"])
    return 0

if __name__=='__main__':
    raise SystemExit(main(*sys.argv[1:]))
