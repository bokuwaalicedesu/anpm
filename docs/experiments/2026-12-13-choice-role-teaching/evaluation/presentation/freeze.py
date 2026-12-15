"""Diagnostic for the explicitly supported question-position and text normalization transform."""
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
import json
import re

folder=Path(__file__).resolve().parent
panel=json.loads((folder.parent/"panel.json").read_bytes())["rows"]
rows=[]
for n,row in enumerate([item for item in panel if item["id"].startswith("N")],1):
    clauses=re.findall(r"[^.!?]+[.!?]",row["prompt"])
    index=next(i for i,clause in enumerate(clauses) if clause.endswith("?"))
    assert index in (0,len(clauses)-1)
    question=clauses.pop(index)
    clauses.insert(0 if index else len(clauses),question)
    prompt="  ".join(s.strip().upper() for s in clauses)
    rows.append({**row,"id":f"T{n}","group":"Question moved and numbers changed","prompt":prompt})
assert len(rows)==6 and not ({r["prompt"].casefold() for r in rows}&{r["prompt"].casefold() for r in panel})
blob=json.dumps({"rows":rows},indent=2,ensure_ascii=False)+"\n"
if (folder/"panel.json").exists(): assert (folder/"panel.json").read_text()==blob
else:
    (folder/"panel.json").write_text(blob)
    (folder/"freeze.json").write_text(json.dumps(dict(panel_sha256=sha256(blob.encode()).hexdigest(),utc=datetime.now(timezone.utc).isoformat(),scope="Developer-informed transformation diagnostic; excluded from natural-language holdout scores."),indent=2)+"\n")
print(sha256(blob.encode()).hexdigest())
