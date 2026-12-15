"""Predeclare a development matrix for positions and stages before the first model result."""
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

D=Path(__file__).resolve().parent
assert not (D/"panel.json").exists()
rows=[]
layouts=[("Joan","Reid"),("Reid","Joan")]
for (first,second), reverse, observed, requested, rank in product(layouts, (False,True),
    ("qualifying","final"),("qualifying","final"),(1,2)):
    label="In qualifying, " if observed=="qualifying" else "In the final, "
    passage=label+(f"{second} came second and {first} finished first." if reverse
                else f"{first} finished first and {second} came second.")
    query=("Who won" if rank==1 else "Who came second")+(" the final?" if requested=="final" and rank==1 else
         " in the final?" if requested=="final" else " in qualifying?")
    grp=("direct" if observed==requested else "limited")
    name=(first, second)[rank-1]
    rows.append(dict(id=f"X{len(rows)+1:02}",group=grp,
        prompt=query+"\n"+passage,observed=observed,requested=requested,
        rank=rank,first=first,second=second,name=name,reverse=reverse))
def write(p, val):
    p.write_text(json.dumps(val,indent=2,ensure_ascii=False)+"\n")
write(D/"panel.json",rows)
write(D/"freeze.json",dict(panel_sha256=sha256((D/"panel.json").read_bytes()).hexdigest(),
    time=datetime.now(timezone.utc).isoformat(),crosses=["two name assignments","two orders of clauses",
    "two observed stages","two requested stages","first or second place"]))
