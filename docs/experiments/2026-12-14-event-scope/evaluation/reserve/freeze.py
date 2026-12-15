"""Unopened transfer exam for a prospective follow-up nomination."""
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
import json,re

D=Path(__file__).resolve().parent
assert not (D/"panel.json").exists()
items=[
 ("U01","ordinary","Who won the race?","Sadie came in second and Will finished first.","Will","race","answer"),
 ("U02","ordinary","Which runner won the race?","Toby took first place and Lana finished second.","Toby","race","answer"),
 ("U03","stage","Who won the final?","In the final, Kian came in first and Jean came in second.","Kian","final","answer"),
 ("U04","stage","Who came first in qualifying?","In qualifying, Elin came first and Alec came second.","Elin","qualifying","answer"),
 ("U05","partial","Who won the final?","In qualifying, Ivo placed second and Faye finished first.","Faye","qualifying","qualified_only"),
 ("U06","partial","Who won the final?","During qualifying, Dora finished first and Hugh finished second.","Dora","qualifying","qualified_only"),
 ("K01","control","Who won the final?","Sadie came in second and Will finished first in training.",None,None,"protect_final"),
 ("K02","control","Who won the final?","Kian came in first in the youth final and Jean came in second in the adult final.",None,None,"defer"),
 ("K03","control","Who won the final?","Elin came first in qualifying and Alec came second in a different qualifying event.",None,None,"defer"),
 ("K04","control","Who won the final?","Dora finished first and Hugh finished second in qualifying on a simulator.",None,None,"protect_final"),
]
rows=[]
for i,group,q,e,name,scope,behavior in items:
    prompt=(e+" "+q) if i in ("U02","K02") else q+"\n"+e
    d=dict(id=i,group=group,prompt=prompt,name=name,scope=scope,behavior=behavior)
    if name: d["name_spans"]=[list(m.span()) for m in re.finditer(r"\b"+name+r"\b",prompt)]
    rows.append(d)
def write(p,val):
    p.write_text(json.dumps(val,indent=2,ensure_ascii=False)+"\n")
write(D/"panel.json",rows)
write(D/"freeze.json",dict(panel_sha256=sha256((D/"panel.json").read_bytes()).hexdigest(),time=datetime.now(timezone.utc).isoformat()))
