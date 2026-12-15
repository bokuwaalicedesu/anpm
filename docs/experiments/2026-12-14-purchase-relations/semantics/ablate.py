"""Post-test removal of model components. No admission and no teacher calls."""
from hashlib import sha256
import json
from pathlib import Path
from moc_purchase_roles import Reader, _latest, decode
from moc_ram import RamAdmissions

dest = Path(__file__).resolve().parent
root = dest.parent
nominee = json.loads((root/"reader/sealed-production.json").read_bytes())
blob = _latest(RamAdmissions(nominee["candidate"]))[1]
assert sha256(blob.encode()).hexdigest()==nominee["hash"]
full = decode(blob).model
compact = full['semantics']
models = {
    "compositional_charts_only": {k:v for k,v in full.items() if k!="semantics"},
    "relations_without_extra_slot_vocabulary": full|dict(semantics=compact|dict(slots=[])),
    "sealed_candidate": full,
}
scores = {}
for mode, data in models.items():
    reader = Reader(data)
    scores[mode] = {}
    for cohort in ("reserve","unseen","fresh"):
        path = root/"evaluation"/cohort
        panel = json.loads((path/"panel.json").read_bytes())
        verified = json.loads((path/"final.grades.json").read_bytes())
        matched, wrong = [], []
        for case,grade in zip(panel,verified,strict=True):
            assert grade["id"]==case["id"]
            ans=reader.read(case["prompt"])
            if ans is None:
                continue
            evidence=grade["observed_ports"]
            if (grade["confirmed"] and ans[0]==grade["observed_cents"] and
                    ans[1]["ports"]==evidence["ports"] and ans[1]["items"]==evidence["items"] and
                    ans[1].get("price_unit")==evidence.get("price_unit")):
                matched.append(grade["id"])
            else:
                wrong.append(grade["id"])
        scores[mode][cohort]=dict(matched=matched,conflicts=wrong)
print(scores)
(dest/"ablation.json").write_text(json.dumps(scores,indent=2)+"\n")
