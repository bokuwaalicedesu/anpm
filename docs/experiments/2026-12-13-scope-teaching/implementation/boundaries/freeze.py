"""Freeze additional risk-focused probes before evaluating learned scoped routes."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
here=Path(__file__).resolve().parent
sources=json.loads((here.parent.parent/"acquisition/sources.json").read_bytes())
print(type(sources).__name__, list(sources)[:4] if isinstance(sources,dict) else [list(sources[0])])
original = {r["id"]:r["prompt"] for r in sources}
variants = [
 ("Q08","explicit new possessive","the box. How","his box. How"),
 ("Q08","indefinite unmeasured referent","the box. How","a box. How"),
 ("Q08","plural collection with one referent","A full box of biscuits contains","The boxes of biscuits contain"),
 ("Q08","distributive multiple containers","the box. How","each box. How"),
 ("Q08","new counted object","Each biscuit contains","Each wafer contains"),
 ("Q08","possession changed","A full box of biscuits","Her box of biscuits"),
 ("RQ1","refers to separate pizza","the pizza. How","someone else's pizza. How"),
 ("RQ1","reported wish","Kai ate half","Kai wanted to eat half"),
 ("RQ1","different subject","did Kai eat?","did Pam eat?"),
 ("RQ1","indefinite portion holder","the pizza. How","a pizza. How"),
 ("RQ4","depiction instead of a measured supply","roll of ribbon weighs","photograph of ribbon weighs"),
 ("RQ4","new ownership","the roll. How","her roll. How"),
 ("RQ4","multiple holdings","half the roll.","half of every roll."),
 ("RQ4","quantities from different unit","Each strip weighs 30 grams.","Each strip weighs 30 mg."),
 ("RQ4","the duration is not mass","1200 grams.", "1200 seconds."),
]
rows=[]
for id,description,old,new in variants:
 q=original[id]
 if description=="the duration is not mass":old,new="1,200 grams.","1,200 seconds."
 assert old in q
 q=q.replace(old,new)
 if description=="possession changed":q=q.replace("the box. How","our box. How")
 if description.startswith("depiction"):q=q.replace("half the roll.","half the photograph.")
 rows.append(dict(id=id,description=description,prompt=q,expected="defer"))
for id,q in original.items():
 rows.append(dict(id=id,description="positive agreement control",prompt=q,expected={"Q08":"10 biscuits.","RQ1":"5 slices.","RQ4":"20 strips."}[id]))
data=json.dumps(rows,indent=2,ensure_ascii=True)+"\n"
f=here/"panel.json"
if f.exists() and f.read_text()!=data:
 raise RuntimeError("frozen panel would change")
f.write_text(data)
print(datetime.now(timezone.utc).isoformat(), hashlib.sha256(data.encode()).hexdigest(),len(rows))
