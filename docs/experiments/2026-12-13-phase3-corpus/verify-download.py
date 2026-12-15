"""Cross-check the acquisition receipts against the pinned inventory and re-hash raw files."""
from datetime import datetime, timezone
from hashlib import file_digest,sha256
import json
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve().parent
RAW = Path.home()/".local/share/anpm/corpora/phase3-v1/raw"
with (HERE/"sources.json").open("rb") as manifest:
    digest = file_digest(manifest,"sha256").hexdigest()
assert digest==(HERE/"sources.sha256").read_text().split()[0]
rows=json.loads((HERE/"sources.json").read_bytes())["files"]
receipts={}
for line in (HERE/"download.log").read_text().splitlines():
    if line.startswith("{"):
        row=json.loads(line)
        assert row["path"] not in receipts
        receipts[row["path"]]=row
assert len(receipts)==len(rows)
start=perf_counter()
checked=[]
for pin in rows:
    path=RAW/pin["dataset"]/pin["path"]
    with path.open("rb") as f:
        actual=file_digest(f,"sha256").hexdigest()
    receipt=receipts[pin["path"]]
    assert path.stat().st_size==receipt["bytes"]==pin["bytes"]
    assert actual==receipt["sha256"]==pin["sha256"]
    checked.append(dict(dataset=pin["dataset"],component=pin["component"],path=pin["path"],bytes=pin["bytes"],sha256=actual,status=receipt["status"]))
report=dict(when_utc=datetime.now(timezone.utc).isoformat(),source_directory=str(RAW),
            inventory_sha256=digest, verified_bytes=sum(f["bytes"] for f in checked), independent_sha256_seconds=perf_counter()-start,
            files=checked)
with (HERE/"source-verification.json").open("x") as out:
    json.dump(report,out,indent=2);out.write("\n")
print(len(checked),report["verified_bytes"],round(report["independent_sha256_seconds"],3))
