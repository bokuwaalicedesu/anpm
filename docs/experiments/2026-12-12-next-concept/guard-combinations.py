"""Post-training diagnostic of unwitnessed modifier + relation combinations on real photos."""
from importlib import import_module
import json
from pathlib import Path
import tarfile
import tempfile

g = import_module("guard-evaluate")
D = Path(__file__).resolve().parent
pinned = "fac2742eb110fe354c095bd821a62f456b1fa0725d3328d54dde0534ae792597"
model = D / "model.json"
if g.digest(model)!=pinned:
    raise ValueError("These diagnostic examples target one frozen model.")
source = json.loads(g.PANEL.read_text())["cases"]
# This panel is deliberately independent of the sealed coverage counts. We used the
# inspected modifier rule's typed domain to pick two meaningful unseen combinations.
rows = []
for tag, cue, relation, base, yes in (
        ("N1","not hotter than","le",0,False), ("N2","not hotter than","le",1,True),
        ("N3","equal to or colder than","le",0,False), ("N4","equal to or colder than","le",1,True),
        ("N5","not cooler than","ge",1,True), ("N6","maybe not hotter than",None,1,None)):
    original = source[base]
    expected = dict(original["expected"])
    if relation:
        g.SEMANTICS[tag] = relation
        expected.update(bags=9 if yes else 2, usd_subtotal="25.20" if yes else "5.60", branch_true=yes)
    rows.append(dict(id=tag,axis=cue,prompt=original["prompt"].replace("is above","is "+cue),
                     image=original["image"],policy="solve_or_defer" if relation else "must_defer",
                     expected=expected if relation else {}))

def arm(path):
    with tempfile.TemporaryDirectory(prefix="anpm-fresh-guards-") as tmp, g.guarded_training() as guard:
        directory=Path(tmp)
        with tarfile.open(g.SEED) as a:
            a.extractall(directory, filter="data")
        store=g.RamAdmissions(directory)
        out=[]
        for row in rows:
            guard.check()
            out.append(g.observe(row,store,path))
        return out

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    result=dict(method="Selected after inspection of the frozen model. Outside sealed results. Real OCR and public dispatch; teacher boundary intercepted.",
         model_sha256=pinned,cases=rows,baseline=arm(None),opt_in=arm(model))
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    for r in result['opt_in']:
        n=r['public_nomination'] or {}
        print(r['case'],r['classification'],n.get('witnessed'),n.get('composed'),n.get('label'))
