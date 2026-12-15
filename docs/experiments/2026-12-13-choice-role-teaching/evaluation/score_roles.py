"""Evaluate a frozen, non-serving span predictor trained exclusively on durable teacher lessons."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import argparse
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
FEATURES=HERE.parent/"role-cues"
sys.path.insert(0,str(FEATURES))
sys.path.insert(0,str(ROOT/"scripts"))
from predict import RoleCues
from moc_ram import RamAdmissions

def read(path):
    return json.loads(path.read_bytes())

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("snapshot",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--reserve",action="store_true")
    args=ap.parse_args()
    if args.output.exists():raise FileExistsError(args.output)
    for line in (FEATURES/"freeze.sha256").read_text().splitlines():
        digest,name=line.split()
        if sha256((FEATURES/name).read_bytes()).hexdigest()!=digest:raise RuntimeError("Shadow model changed since freeze")
    root=args.snapshot.resolve(strict=True);store=RamAdmissions(root)
    model=RoleCues();trained={};traces=[];coached=set()
    for path in sorted((root/"router-teaching-v1/done").glob("*.json")):
        receipt=read(path)
        form=receipt.get("role_form");labels=receipt.get("source_roles")
        if receipt.get("decision") not in ("admitted","verified") or not form or not labels:continue
        key=form["contract_id"]
        if key in trained:continue
        bound=store.lookup_execution(form["form"])
        if not bound or bound["program"]!=form["program"]:raise RuntimeError("Journal and checkpoint differ")
        model.teach(receipt["prompt"],labels)
        coached.add(" ".join(receipt["prompt"].casefold().split()))
        trained[key]=dict(review_id=receipt["id"],teacher_id=receipt["teacher_id"],form_id=key,
            authored=bool(receipt.get("role_parent")),review_key=receipt.get("review_key"))
    folders=[HERE,HERE/"presentation"]+[HERE/"reserve"]*args.reserve
    for folder in folders:
        data=(folder/"panel.json").read_bytes()
        if sha256(data).hexdigest()!=read(folder/"freeze.json")["panel_sha256"]:raise RuntimeError("Case changed")
        for c in json.loads(data)["rows"]:
            literal=" ".join(c["prompt"].casefold().split()) in coached
            if literal and (c["group"].startswith("Independent") or c["group"].startswith("Reserve")):
                raise ValueError("An independent item was directly exposed. Review the split before reporting.")
            pair=model.predict(c["prompt"])
            target=(c["choices"],c["slots"]) if c["expected"] is not None else None
            if target:
                result="both roles correct" if pair==target else "wrong pair" if pair else "abstained"
            else:
                result="pair on control" if pair else "abstained on control"
            traces.append(dict(id=c["id"],group=c["group"],exact_training_text=literal,expected=target,predicted=pair,grade=result,
                choices_correct=bool(pair and pair[0]==target[0]) if target else None,
                slots_correct=bool(pair and pair[1]==target[1]) if target else None))
    groups={}
    for g in dict.fromkeys(row["group"] for row in traces):
        sub=[r for r in traces if r["group"]==g]
        groups[g]=dict(results=dict(Counter(r["grade"] for r in sub)),n=len(sub),
               choices_correct=sum(r["choices_correct"] is True for r in sub),slots_correct=sum(r["slots_correct"] is True for r in sub))
    args.output.write_text(json.dumps(dict(usage="Shadow prediction, barred from serving",snapshot=str(root),verified_forms=list(trained.values()),
         review_count=len(trained),span_observations=dict(model.observations),groups=groups,cases=traces),indent=2)+"\n")
    print(len(trained),groups)
if __name__=="__main__": main()
