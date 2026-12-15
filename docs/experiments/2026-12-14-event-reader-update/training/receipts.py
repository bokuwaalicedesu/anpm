"""Archive native observations and count distinct inference calls across both passes."""
from collections import Counter
from hashlib import sha256
import json,sys,tarfile
from pathlib import Path

D=Path(__file__).resolve().parent
CACHE=Path.home()/".cache/anpm/study/2026-12-14-event-reader-update"
KIND="event-reader-extension.v1"
ARMS=("candidate","reviewed")
archive=D/"native.tar.gz"
def read(p):return json.loads(p.read_bytes())

def write_archive():
    assert not archive.exists()
    partial=archive.with_suffix(".partial")
    with tarfile.open(partial,"w:gz",compresslevel=6) as proof:
        for f in sorted(D.glob("fallback-*.json")):
            proof.add(f,arcname=f.name)
        for arm in ARMS:
            root=CACHE/arm
            proof.add(D/(arm+"-worker.json"),arcname=arm+"-worker.json")
            for path in sorted((root/KIND).rglob("*.json")):
                proof.add(path,arcname=str(Path(arm)/path.relative_to(root)))
    partial.replace(archive)

def measure():
    calls={}
    def add(uid,category,p,d,ms,file):
        row=dict(category=category,prompt=p,decode=d,elapsed_ms=ms,file=file)
        if uid in calls:
            assert {k:v for k,v in row.items() if k!="file"}=={k:v for k,v in calls[uid].items() if k!="file"}
        else:
            calls[uid]=row
    with tarfile.open(archive) as proof:
        for member in proof.getmembers():
            name=member.name
            data=json.loads(proof.extractfile(member).read())
            if name.startswith("fallback-"):
                native=data["request"]["native"]
                add(native["id"],"foreground",native["prompt_rows"],native["decode_rows"],native["elapsed_ms"],name)
            elif name.endswith("-worker.json"):
                for row in data["rows"].values():
                    for q in row.get("probes",[]):
                        add(q["request_id"],"domain nomination",q["prompt_positions"],q["decode_positions"],q["elapsed_ms"],name)
            elif "native" in data:
                n=data["native"]
                add(n["id"],"structured teaching",n["prompt_rows"],n["decode_rows"],n["elapsed_ms"],name)
    groups={}
    for label in ("foreground","domain nomination","structured teaching","total"):
        rows=[v for v in calls.values() if v["category"]==label or label=="total"]
        p=sum(v["prompt"] for v in rows)
        d=sum(v["decode"] for v in rows)
        groups[label]=dict(calls=len(rows),prompt=p,decode=d,positions=p+d,native_seconds=round(sum(v["elapsed_ms"] for v in rows)/1000,3))
    return dict(groups=groups,sha256=sha256(archive.read_bytes()).hexdigest(),receipts=calls)
if sys.argv[1:]==["archive"]:
    write_archive()
    result=measure()
    (D/"cost.json").write_text(json.dumps(result,indent=2)+"\n")
else:
    result=measure()
    assert result==read(D/"cost.json")
print(result["groups"])
