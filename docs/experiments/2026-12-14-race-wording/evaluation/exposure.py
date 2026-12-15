"""Search the native teaching archive for exact normalized survey prompts."""
import json,re,tarfile,sys
from pathlib import Path
from hashlib import sha256

D=Path(__file__).resolve().parent
def norm(text):
    return " "+" ".join(re.findall(r"[a-z0-9]+",text.casefold()))+" "
def text(obj):
    if isinstance(obj,str):
        yield obj
        if obj.lstrip().startswith(("{","[")):
            try: decoded=json.loads(obj)
            except ValueError:return
            yield from text(decoded)
    elif isinstance(obj,list):
        for x in obj:yield from text(x)
    elif isinstance(obj,dict):
        for x in obj.values():yield from text(x)

def main(archive):
    calls={}
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.endswith('.json'): continue
            row=json.loads(tar.extractfile(member).read())
            if not isinstance(row,dict):continue
            src=row.get('request',row)
            if not isinstance(src,dict):continue
            native=src.get('native')
            if not isinstance(native,dict) or not native.get('id'):continue
            prompt=native.get('rendered_prompt') or native.get('prompt') or row.get('user') or src.get('prompt')
            fields=[prompt or "",native.get('answer',''),row.get('system',''),row.get('user','')]
            calls.setdefault(native['id'],set()).update(norm(s) for s in text(fields))
    assert calls
    hits={}
    for panel in ('target','controls','basis-controls','fresh','name-swaps'):
        hits[panel]={r['id']:[uid for uid,ts in calls.items() if any(norm(r['prompt']) in t for t in ts)]
                     for r in json.loads((D/(panel+'.json')).read_bytes())}
    (D/'exposure.json').write_text(json.dumps(dict(archive_sha256=sha256(archive.read_bytes()).hexdigest(),inspected_exchanges=len(calls),hits=hits),indent=2)+"\n")
    print(len(calls),{p:[k for k,v in h.items() if v] for p,h in hits.items()})
if __name__=='__main__':main(Path(sys.argv[1]))
