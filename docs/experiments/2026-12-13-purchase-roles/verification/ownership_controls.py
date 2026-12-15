"""External wrong-owner, wrong-basis and missing-total regressions on the learned reader."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
from inkling import save_report
from moc_ram import RamAdmissions
from moc_purchase_roles import lookup

HERE=Path(__file__).resolve().parent
BASKET="The cafe bought 8 aprons and 5 towels for $79."
UNIT="Towels were $3 apiece."
GOAL="What did one apron cost?"
CASES = (
    ("single-price positive",BASKET,UNIT,GOAL,800),
    ("change the price owner",BASKET,"Aprons were $3 apiece.","What did one towel cost?",1100),
    ("outside price",BASKET,"Gloves were $3 apiece.",GOAL,None),
    ("different customer's rate",BASKET,"Another cafe's towels were $3 apiece.",GOAL,None),
    ("offered but unpaid",BASKET,"The cafe turned down towels at $3 apiece.",GOAL,None),
    ("group rate",BASKET,"All five towels together cost $3.",GOAL,None),
    ("different currency",BASKET,"Towels were €3 apiece.",GOAL,None),
    ("uncertain target",BASKET,UNIT,"What did one of those cost?",None),
    ("wrong output type",BASKET,UNIT,"What fraction of the total was spent on aprons?",None),
    ("negative price",BASKET,"Towels were $20 apiece.",GOAL,None),
    ("unknown fee","The cafe bought 8 aprons and 5 towels for $79 including a service charge.",UNIT,GOAL,None),
    ("discount only on some","The cafe bought 8 aprons and 5 towels for $79.", "Some towels were $3 apiece.",GOAL,None),
    ("target item absent",BASKET,UNIT,"What did one glove cost?",None),
    ("estimated price",BASKET,"The towels were probably $3 apiece.",GOAL,None),
    ("quantity owned by different buyer","The cafe bought 8 aprons, the hotel bought 5 towels, and the cafe paid $79.",UNIT,GOAL,None),
    ("an alternative quantity","The cafe bought 8 aprons or 5 towels for $79.",UNIT,GOAL,None),
)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("store",type=Path)
    ap.add_argument("label")
    args=ap.parse_args()
    store=RamAdmissions(args.store)
    results=[]
    for name,b,p,g,cents in CASES:
        prompt=" ".join((b,p,g))
        result=lookup(store,prompt)
        observed=result[0] if result else None
        results.append(dict(test=name,prompt=prompt,expected_cents=cents,observed_cents=observed,correct=cents==observed))
    save_report(HERE/(args.label+"-ownership-controls.json"),dict(
        reader_only=True,source_digest=sha256(Path(__file__).read_bytes()).hexdigest(),
        correct=sum(r["correct"] for r in results),total=len(results),results=results))
    print([(r["test"],r["observed_cents"]) for r in results if not r["correct"]])
    return not all(r["correct"] for r in results)

if __name__=="__main__":
    raise SystemExit(main())
