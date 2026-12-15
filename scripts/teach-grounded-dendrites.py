"""Collect bounded, pixel-bound native responses for the declared development observations."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from moc_client import native_control
from moc_admission import ram_admission_store
from moc_context_links import inventory
from moc_grounded_dendrites import SCHEMA
from moc_dendrite_training import discover
from moc_curriculum import write_durable
from moc_grounded_vision import read_ocr
from moc_ram_guard import require_headroom


def evidence(image):
    return {"attachment":image.name,"image_sha256":sha256(image.read_bytes()).hexdigest(),
            "OCR from the attached PNG":[{"text":l.text,"bounds":[l.left,l.top,l.right,l.bottom]} for l in read_ocr(image)]}


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("--out",required=True,type=Path)
    ap.add_argument("--store",type=Path,help="Submit each validated native lesson to this growing ANPM")
    ap.add_argument("--replay-only",action="store_true",help="Require existing real native observations")
    ap.add_argument("--report",type=Path)
    args=ap.parse_args()
    out=args.out
    store=ram_admission_store(args.store) if args.store else None
    def snapshot():
        traces,errors=inventory(store.path)
        if errors: raise ValueError(errors)
        return {"graphs":{p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(store.path.glob("*.apm"))},
                "links":[l.__dict__ for l in traces]}
    report={"before":snapshot(),"events":[]} if store else {}
    subprocess.run(["sha256sum","-c",str(out/"development.sha256")],check=True)
    for case in json.loads((out/"development.json").read_text()):
        image=out/"assets"/(case["id"]+".png")
        observations=evidence(image)
        path=out/"teacher"/(case["id"]+".json")
        require_headroom()
        if path.exists():
            raw=json.loads(path.read_text())
        elif args.replay_only:
            raise FileNotFoundError(path)
        else:
            raw=native_control(case["prompt"],"2026-12-07T00:00:00+00:00",grounded_evidence=observations,max_tokens=2048)
            write_durable(path,raw)
        if store:
            observation={"schema":SCHEMA,"image":image,"truth":case["truth"],"prompt":case["prompt"],"teacher":raw}
            report["events"].append({"id":case["id"],**discover(store,lesson=observation)["grounded"]})
        print(case["id"],raw["answer"][:120],flush=True)
    if store and args.report:
        report["after"]=snapshot()
        write_durable(args.report,report)


if __name__=="__main__":
    main()
