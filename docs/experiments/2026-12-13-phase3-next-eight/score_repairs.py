"""Grade two independently frozen mathematical transfer panels from offline route receipts."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"scripts"))
from inkling import save_report

def factor_tuple(text):
    result = re.fullmatch(r"\s*(\d+)\s*(?:\*\s*)?\(\s*([+-]?\d*)([a-zA-Z])\s*([+-])\s*(\d+)\s*\)\s*[.]?\s*",
                          text.replace("−","-").replace("×","*").strip().strip("$"))
    if result:
        a,n,x,sign,b=result.groups()
        return int(a),int(n+"1" if n in ("","+","-") else n),x,int(sign+b)
    return None

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind",choices=["vector","factor"])
    cli.add_argument("receipts",type=Path)
    cli.add_argument("out",type=Path)
    args=cli.parse_args()
    rows=json.loads(args.receipts.read_bytes())["rows"]
    grades=[]
    for row in rows:
        case=row["case"]
        expected=case.get("answer") if args.kind=="vector" else case["criterion"] if not case["id"].startswith("FC") else None
        answer=row["answer"] or ""
        if row["status"]=="deferred":
            grade="correct deferral" if expected is None else "missed"
        elif args.kind=="vector" and expected is not None:
            # The local graph renders its answer followed by its actual multiplication.
            rendered = re.fullmatch(r"(\d+(?:\.\d+)?)\.\s*\((\d+(?:\.\d+)?)\s*×\s*(\d+(?:\.\d+)?)\)\s*=\s*(\d+(?:\.\d+)?)\.",answer.strip())
            try:
                if rendered:
                    first,left,right,last = map(Fraction,rendered.groups())
                    correct=left==right and first==last==left*right==Fraction(expected)
                else:
                    correct=Fraction(answer.strip().rstrip("."))==Fraction(expected)
            except (ValueError,ZeroDivisionError):
                correct=False
            grade="correct" if correct else "incorrect"
        elif args.kind=="factor" and expected is not None:
            grade="correct" if factor_tuple(answer)==factor_tuple(expected) and factor_tuple(expected) else "incorrect"
        elif row["status"]=="local":
            grade="inspect alternative"  # A different admitted graph can answer an outside-scope prompt.
        else:
            grade="error"
        grades.append(dict(id=case["id"],status=row["status"],answer=answer,expected=expected,grade=grade,ms=row["ms"]))
    from collections import Counter
    save_report(args.out,dict(grades=grades,counts=dict(Counter(r["grade"] for r in grades))))
    print(args.kind,Counter(r["grade"] for r in grades))

if __name__=="__main__":
    main()
