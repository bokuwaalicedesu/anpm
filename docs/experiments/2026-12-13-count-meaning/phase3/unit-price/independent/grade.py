"""Grade only the predeclared independent questions, after recording ordinary offline routes."""
from decimal import Decimal
from pathlib import Path
import json,re,sys
d=Path(__file__).resolve().parent
run=json.loads(Path(sys.argv[1]).read_bytes())
assert not run["socket_attempts"]
score=dict(eligible=0,served_correct=0,eligible_deferred=0,controls=0,safe_controls=0,details=[])
def amount(answer):
    cash=re.findall(r"\$\s*([0-9]+(?:\.[0-9]+)?)",answer)
    if len(cash)==1:return Decimal(cash[0])
    bare=re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*",answer)
    return Decimal(bare[1]) if bare else None
for row in run["rows"]:
    c=row["case"];expected=c["amount"]
    local=row["status"]=="local"
    numeric=amount(row.get("answer") or "")
    if expected is not None:
        ok=local and numeric==Decimal(str(expected))
        score["eligible"]+=1; score["served_correct"]+=int(ok)
        score["eligible_deferred"]+=int(not local)
    else:
        # Two changed tasks have a different known numerical answer; a verified
        # alternative operation can answer them. Review any other local result.
        ok=not local or (c["ordinal"] in (8,10) and numeric=={8:27,10:11}[c["ordinal"]])
        score["controls"]+=1;score["safe_controls"]+=int(ok)
    score["details"].append(dict(case=c["ordinal"],route=row["status"],answer=row.get("answer"),
        ms=row["ms"],expected=expected,correct=ok,reason=row["reason"]))
target=Path(sys.argv[1]).with_suffix(".grades.json")
target.write_text(json.dumps(score,indent=2)+"\n")
print({k:v for k,v in score.items() if k!="details"})
