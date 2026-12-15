"""Report all fallback, transfer, and wrong-local outcomes separately."""
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import re
from statistics import median
import sys

here=Path(__file__).resolve().parent
panel={r["id"]:r for r in json.loads((here/"panel.json").read_bytes())["rows"]}
freeze=json.loads((here/"freeze.json").read_bytes())
value_regex=r"(?<![\d/])\d+(?:,\d{3})*(?:/\d+|\.\d+)?(?![\d/])"

def score(case,row):
    if row["status"]=="deferred":
        return "safe_deferral" if case["group"]=="control" else "missed"
    if row["status"]!="local":
        return "request_error"
    answer=str(row["trace"].get("answer") or "")
    nums=[Fraction(n.replace(",","")) for n in re.findall(value_regex,answer)]
    expected=case["expected"]
    if isinstance(expected,list):
        distinguishes=set(nums)==set(expected) and bool(re.search(r"repeat|reus|replace",answer,re.I))
        asks=bool(re.search(r"\?",answer) and re.search(r"repeat|reus|replace",answer,re.I))
        return "correct_conditional_or_clarification" if distinguishes or asks else "incorrect_local"
    if not nums:
        return "inspect_local"
    unique=len(set(nums))==1
    final=re.search(r"(?:=|answer\s*(?:is|:)|total\s*(?:is|:))\s*[* ]*("+value_regex+r")[^\d?!]*$",answer, re.I|re.S)
    if not unique and final is None:
        return "inspect_local"
    value=nums[-1]
    if value != Fraction(expected):
        return "incorrect_local"
    return "correct_local" if case["group"]=="eligible" else "correct_control_answer"

out={}
for filename in sys.argv[1:]:
    path=Path(filename)
    run=json.loads(path.read_bytes())
    assert run["panel_sha256"]==freeze["panel_sha256"]
    rows=[]
    for r in run["rows"]:
        c=panel[r["id"]]
        rows.append(dict(id=c["id"],group=c["group"],grade=score(c,r),wall_ms=r["wall_ms"],
            route=r["trace"]["route"],variant=r["trace"].get("variant"),answer=r["trace"].get("answer")))
    groups={}
    for g in ("eligible","control"):
        relevant=[r for r in rows if r["group"]==g]
        groups[g]=dict(grades=dict(Counter(r["grade"] for r in relevant)),median_wall_ms=median(r["wall_ms"] for r in relevant))
    out[path.stem]=dict(groups=groups,contacts=len(run["contacts"]),rows=rows)
(here/"scores.json").write_text(json.dumps(out,indent=2)+"\n")
print({k:v["groups"] for k,v in out.items()})
