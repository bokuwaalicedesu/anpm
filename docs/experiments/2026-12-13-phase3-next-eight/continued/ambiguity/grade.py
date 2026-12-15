"""Score learned clarifications separately from teacher deferral and numerical answers."""
from collections import Counter
import json
from pathlib import Path
import re
here=Path(__file__).resolve().parent
results={}
for name,inputs,before,after in (
        ("diagnostic","panel.json","before.json","after.json"),
        ("controlled_transfer","transfer-controlled.json","controlled-before.json","controlled-after.json"),
        ("independent","fresh-independent.json","independent-before.json","independent-after.json")):
    panel=json.loads((here/inputs).read_bytes())
    rows=panel if isinstance(panel,list) else panel["rows"]
    group={}
    for tense,filename in (("before",before),("after",after)):
        receipt=json.loads((here/filename).read_bytes())
        assert not receipt["contacts"]
        scores=[]
        for case,r in zip(rows,receipt["rows"],strict=True):
            assert case["id"]==r["id"]
            expected=case["expected"]
            solved=False
            grade="deferred"
            q=r.get("answer") or ""
            if r["status"]=="local":
                negative=r.get("negative_lesson") or {}
                if negative.get("decision")=="hit" and negative.get("reason")=="missing_equal_event_count":
                    m=re.search(r"At (\d+) additions the rate would be (\d+) (?:\w+) per day; at (\d+), it would be (\d+)\.",q)
                    valid_math=bool(m and int(m[1])*int(m[2])==int(m[3])*int(m[4]) and int(m[1])!=int(m[3]))
                    if valid_math and "final" in case:
                        valid_math=int(m[1])*int(m[2])==case["final"]-case["initial"]
                    solved=bool(expected=="clarify_days" and q.startswith("How many daily additions") and valid_math)
                    grade="correct_clarification" if solved else "wrong_clarification"
                else:
                    value=case.get("value") or (case.get("implied_rates") or [None])[0]
                    solved=bool(expected=="integer" and re.fullmatch(rf"(?:x\s*=\s*)?{value}(?:\s+\w+(?: per day)?)?[.!]?",q,re.I))
                    grade="correct_integer" if solved else "unexpected_local"
            elif r["status"]!="deferred":
                grade="error"
            scores.append(dict(id=r['id'],expected=expected,grade=grade,served_correct=solved,ms=r["ms"]))
        group[tense]=dict(scores=scores,grades=dict(Counter(x["grade"] for x in scores)))
    results[name]=group
(here/"grades.json").write_text(json.dumps(results,indent=2)+"\n")
for name,g in results.items():print(name,g["before"]["grades"],g["after"]["grades"])
