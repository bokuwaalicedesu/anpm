"""Collect deduplicated, attributable receipts and per-publication elapsed wall time."""
import json,gzip,hashlib
from pathlib import Path
from datetime import datetime
d=Path(__file__).resolve().parent
r=json.loads((d/"costs.json").read_bytes())
store=Path.home()/".local/state/anpm/pathways"
folder=store/"count-scope-evidence/count-assertion-tiles.v1"
known={x["id"]:x for x in r["receipts"]}
for f in sorted(folder.glob("*/*/*.json")):
    packet=json.loads(f.read_bytes());x=packet.get("native") or {}
    if x.get("id"):known[x["id"]]=dict(id=x["id"],source="assertions",kind="structured",prompt=x.get("prompt_rows",0),decode=x.get("decode_rows",0),ms=x.get("elapsed_ms",0))
for path in [d/"grammar",store/"count-scope-evidence/count-assignment-operator.v1"]:
    for f in sorted(path.rglob("*.json")):
        packet=json.loads(f.read_bytes())
        if not isinstance(packet,dict):continue
        x=packet.get("native") or {}
        if x.get("id"):
            known.setdefault(x["id"],dict(id=x["id"],source="operator curricula",kind="structured" if packet.get("schema") else "native",
                prompt=x.get("prompt_rows",0),decode=x.get("decode_rows",0),ms=x.get("elapsed_ms",0)))
times={}
for f in sorted(set([d/"publication-ram.json",d/"grammar/publication-ram.json",d/"badge-recheck-ram.json",*d.glob("grammar/*publication-ram.json"),*d.glob("grammar/narrative/*ram.json")])):
    x=json.loads(f.read_bytes())
    times[str(f.relative_to(d))]={"whole_worker_ms":1000*(datetime.fromisoformat(x["finished"])-datetime.fromisoformat(x["started"])).total_seconds(),"available_percent_min":x["minimum_percent"]}
out={"total_calls":len(known),"prompt_positions":sum(x["prompt"] for x in known.values()),
     "decode_positions":sum(x["decode"] for x in known.values()),"native_elapsed_ms_sum":sum(x["ms"] for x in known.values()),
     "supervised_worker_wall":times,"ids":sorted(known),"counts_by_study":{}}
for group in ("observations","assertions","operator curricula"):
    rows=[v for v in known.values() if (v["source"] if v["source"] in ("assertions","operator curricula") else "observations")==group]
    out["counts_by_study"][group]=dict(calls=len(rows),positions=sum(v["prompt"]+v["decode"] for v in rows))
from collections import Counter
out["kinds"]=dict(Counter(v["kind"] for v in known.values()))
(d/"attributable-costs.json").write_text(json.dumps(out,indent=2)+"\n")
with gzip.open(d/"teacher-inventory.jsonl.gz","wt",encoding="utf8") as f:
    for key,row in sorted(known.items()):f.write(json.dumps(row)+"\n")
print({k:v for k,v in out.items() if k!="ids"})
