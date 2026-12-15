"""Vary names and ordered roles while keeping each of the six target constructions."""
from pathlib import Path
import hashlib,json,re
from datetime import datetime, timezone
D=Path(__file__).resolve().parent
raw=json.loads((D/"target.json").read_bytes())
out=[]
for c in raw:
    elements=list(c["ranks"].values())[0]
    for i,pair in enumerate((("Samira","Jett"),("Jett","Samira"))):
        ids=dict(zip(elements,pair))
        def replace(s):return re.sub(r"\b("+"|".join(ids)+r")\b",lambda m:ids[m[0]],s)
        out.append(dict(c,id=c["id"]+"-"+str(i+1),prompt=replace(c["prompt"]),name=ids.get(c["name"]),ranks={s:list(pair) for s in c["ranks"]},source_id=c["id"]))
dest=D/"name-swaps.json"
with dest.open("x") as f:f.write(json.dumps(out,indent=2)+"\n")
with (D/"name-swaps.freeze.json").open("x") as f:json.dump(dict(time=datetime.now(timezone.utc).isoformat(),hash=hashlib.sha256(dest.read_bytes()).hexdigest()),f,indent=2)
