"""Check whether any evaluation prompt was already in a visible answer or serialized input."""
from pathlib import Path
from hashlib import sha256
import json,re,tarfile
from collections import Counter

D=Path(__file__).resolve().parent
tpath=D.parent/"training/native.tar.gz"
calls={}
def flatten(value):
    if isinstance(value,str):
        yield value
        if value.lstrip().startswith("{"):
            try: yield from flatten(json.loads(value))
            except (ValueError, RecursionError): pass
    elif isinstance(value,dict):
        for v in value.values():yield from flatten(v)
    elif isinstance(value,list):
        for v in value:yield from flatten(v)
def norm(s):return " ".join(re.findall(r"[A-Za-z0-9]+",s.lower()))
with tarfile.open(tpath) as archive:
    for f in archive.getmembers():
        a=json.loads(archive.extractfile(f).read())
        n=a["request"]["native"] if f.name=="foreground.json" else a.get("native")
        if n and n["id"] not in calls:
            texts=[*flatten(n.get("rendered_prompt","")),*flatten(n.get("prompt","")),*flatten(n.get("answer",""))]
            calls[n["id"]]=[norm(text) for text in texts]
out={}
for subset in ("","reserve"):
    matches={}
    cases=json.loads((D/subset/"panel.json").read_bytes())
    for c in cases:
        prompt=norm(c["prompt"])
        calls_matching=[uid for uid,texts in calls.items() if any(" "+prompt+" " in " "+t+" " for t in texts)]
        matches[c["id"]]=calls_matching
    out[subset or 'first']=matches
result=dict(archive_sha256=sha256(tpath.read_bytes()).hexdigest(),inspected_calls=len(calls),full_prompt_matches=out)
(D/"exposure.json").write_text(json.dumps(result,indent=2)+"\n")
print(len(calls),{k:[(i,len(v)) for i,v in hits.items() if v] for k,hits in out.items()})
