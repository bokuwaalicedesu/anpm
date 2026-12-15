"""Compare exact subsets of each independently qualified lesson in fresh, disposable stores."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import os
import shutil
from tempfile import TemporaryDirectory

from acquire import HERE, STORE
from run_edits import run
from moc_router_cycle import _journal, _merge, _publish, _read, _load_bank
from moc_admission import ram_admission_store

RING=HERE.parents[1]/"2026-12-13-ring-color-followup/teaching/revised-personal/worker.json"
SPHERE=HERE.parents[1]/"2026-12-13-ring-color-followup/teaching/prospective-rerun/worker.json"


def arm(name,keep,output=None):
    os.environ.update(ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    with TemporaryDirectory(prefix="anpm-sphere-paint-") as work:
        dest=Path(work)/"pathways"
        shutil.copytree(STORE,dest)
        store=ram_admission_store(dest)
        bank=_load_bank(store)
        sourcebank=dict(bank)
        proofs=[SPHERE,RING]
        if keep: proofs.append(keep)
        assembled=[]
        for proof in proofs:
            receipt=_read(proof)
            assert receipt["decision"]=="verified",proof
            rule,=receipt["rules"]
            if rule in assembled:
                raise ValueError("Duplicate source lesson")
            assembled.append(rule)
            shutil.copy2(proof, _journal(store)/"done"/(receipt["id"]+".json"))
        selected=[rule for rule in assembled if not (
                (name=="without-sphere" and rule.get("noun")=="sphere") or
                (name=="without-preservation" and rule["family"]=="scene.preserve-color.v1"))]
        empty=dict(bank,rules=[],conflicts=[])
        combined,changed=_merge(empty,[dict(rules=selected)])
        if not changed: raise ValueError("Empty experiment bank")
        _publish(_journal(store),combined)
        graph_ids=[r.get("sources",[]) for r in selected]
        for ids in graph_ids:
            for key in ids:
                if len(key)==64 and not (dest/"scene-pathways-v1"/(key+".bin")).exists():
                    raise ValueError("Qualified source absent from captured bank: "+key)
        out=output or HERE/name
        run(out,dest)
        (out/"active-bank.bin").write_bytes((_journal(store)/"model.bin").read_bytes())
        meta=dict(arm=name,source_bank_ids=[r["key"] for r in sourcebank["rules"]],rules=selected,
                  bank_sha256=sha256((out/"active-bank.bin").read_bytes()).hexdigest(),
                  teaching_receipts=[dict(id=_read(p)["id"],file=p.name,sha256=sha256(p.read_bytes()).hexdigest()) for p in proofs])
        (out/"bank-sources.json").write_text(json.dumps(meta,indent=2)+"\n")

if __name__=="__main__":
    cli=ArgumentParser()
    cli.add_argument("name",choices=("before-two-authorizations","after","without-sphere","without-preservation"))
    cli.add_argument("--keep",type=Path)
    cli.add_argument("--out",type=Path,help="New directory for an independent repeat")
    args=cli.parse_args()
    assert (args.name=="before-two-authorizations")== (args.keep is None)
    arm(args.name,args.keep,args.out)
