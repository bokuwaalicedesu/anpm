"""Check exact normalized prompt exposure in locally recorded acquisition exchanges."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

D=Path(__file__).resolve().parent
def load(p):
    return json.loads(p.read_bytes())
def norm(t):
    return " "+" ".join(re.findall(r"[a-z0-9]+",t.casefold()))+" "

def strings(obj):
    if isinstance(obj,str):
        yield obj
        if obj.lstrip().startswith(("{","[")):
            try:
                embedded=json.loads(obj)
            except ValueError:
                return
            yield from strings(embedded)
    elif isinstance(obj,list):
        for value in obj:
            yield from strings(value)
    elif isinstance(obj,dict):
        for value in obj.values():
            yield from strings(value)

paths=list((D.parent/"training").glob("fallback-*.json"))
for arg in sys.argv[1:]:
    extra=Path(arg).expanduser()
    paths.extend(extra.rglob("*.json") if extra.is_dir() else [extra])
calls={}
for p in paths:
    data=load(p)
    if not isinstance(data,dict):
        continue
    a=data.get("request",data)
    native=a.get("native") if isinstance(a,dict) else None
    if not isinstance(native,dict) or not native.get("id"):
        continue
    uid=native["id"]
    prompt=native.get("rendered_prompt") or native.get("prompt")
    if not prompt:
        prompt=data.get("user") or a.get("prompt")
    fields=[prompt or "",native.get("answer","")]
    for s in strings(fields):
        calls.setdefault(uid,set()).add(norm(s))
assert calls
hits={}
for panel in ["target","controls","fresh","changed-names"]:
    cases=load(D/(panel+".json"))
    hits[panel]={r["id"]:sorted(uid for uid,terms in calls.items() if any(norm(r["prompt"]) in t for t in terms)) for r in cases}
(D/"exposure.json").write_text(json.dumps(dict(inspected_exchanges=len(calls),full_question_hits=hits),indent=2)+"\n")
print(len(calls),{k:[i for i,matches in v.items() if matches] for k,v in hits.items()})
