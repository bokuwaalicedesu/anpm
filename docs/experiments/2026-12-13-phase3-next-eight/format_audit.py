"""Check only objective textual constraints in selected Phase 3 teacher answers."""
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
SOURCES = {
    49:(HERE.parent/"2026-12-13-phase3-after-scope",{"sentences_min":7,"postscript":"P.P.S.","phrases":["AI","automation","efficiency","data analysis","customer experience","decision-making","cost reduction"]}),
    56:(HERE.parent/"2026-12-13-phase3-after-scope",{"sentences_min":3,"postscript":"P.S.","because_min":2}),
    63:(HERE,{"bullets_min":3}),
    70:(HERE/"continued",{"bullets_exact":3,"postscript":"P.S.","sentences_min":3}),
}
out=[]
for ordinal,(folder,rubric) in SOURCES.items():
    path=folder/"batch"/f"row-{ordinal}.json"
    if not path.exists():
        continue
    row=json.loads(path.read_bytes())
    answer=row["answer"]
    marker=rubric.get("postscript","")
    if marker:
        position=answer.rfind(marker)
        body=answer[:position] if position>=0 else answer
        post=position>=0 and bool(answer[position+len(marker):].strip()) and "\n\n" not in answer[position+len(marker):].strip()
    else:
        body=answer
        post=None
    sentences=len(re.findall(r"[!?.]+(?=\s|$)",body))
    bullets=len(re.findall(r"^\s*\*\s+\S",body,re.MULTILINE))
    because=len(re.findall(r"\bbecause\b",body,re.I))
    checks={}
    if "sentences_min" in rubric:checks["sentences"]=sentences>=rubric["sentences_min"]
    if marker:checks["postscript"]=post
    if "bullets_min" in rubric:checks["bullets"]=bullets>=rubric["bullets_min"]
    if "bullets_exact" in rubric:checks["bullets"]=bullets==rubric["bullets_exact"]
    if "because_min" in rubric:checks["because"]=because>=rubric["because_min"]
    for term in rubric.get("phrases",[]):
        checks[term]=bool(re.search(r"\b"+re.escape(term)+r"\b",answer,re.I))
    out.append(dict(ordinal=ordinal,rubric=rubric,counts={"sentence_endings_before_postscript":sentences,
        "markdown_star_bullets":bullets,"because":because},checks=checks,all_checked_requirements_met=all(checks.values())))
(HERE/"format-audit.json").write_text(json.dumps(out,indent=2)+"\n")
print([(r["ordinal"],r["all_checked_requirements_met"]) for r in out])
