"""Meter the extra receipts, including unsuccessful prototypes. Omit public stream originals."""

import json, sys, tarfile
from pathlib import Path
from hashlib import sha256

study = Path(__file__).parent
name = sys.argv[1]
folder = study / ("relative-price/coaching" if name == "relative" else name)
kind = {
    "integers": "discrete-integer-language.v1",
    "ports": "typed-two-port.v1",
    "relative": "typed-two-port.v1",
}[name]
source = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed" / name / kind
target = folder / "native.tar.gz"
if not target.exists():
    assert source.is_dir()
    with tarfile.open(target, "w:gz") as files:
        for p in sorted(source.rglob("*.json")):
            files.add(p, arcname=str(p.relative_to(source)))
calls = []
reused = (
    {
        item["id"]
        for item in json.loads((study / "ports" / "cost.json").read_text())["rows"]
    }
    if name == "relative"
    else set()
)
with tarfile.open(target, "r:gz") as files:
    for name in files.getnames():
        record = json.loads(files.extractfile(name).read())
        if not isinstance(record, dict) or "native" not in record:
            continue
        n = record["native"]
        if n["id"] in reused:
            assert "opposite-BOTH/" in name
            continue
        calls.append(
            dict(
                id=n["id"],
                file=name,
                finish=n["finish_reason"],
                prompt=n["prompt_rows"],
                decode=n["decode_rows"],
                positions=n["prompt_rows"] + n["decode_rows"],
                cache=n["engine_timings"]["cache_n"],
                elapsed_ms=n["elapsed_ms"],
            )
        )
assert calls and len(set(c["id"] for c in calls)) == len(calls)


def total(rows):
    return dict(
        calls=len(rows),
        **{
            k: round(sum(r[k] for r in rows), 3)
            for k in ("prompt", "decode", "positions", "cache", "elapsed_ms")
        },
    )


result = dict(
    total=total(calls),
    archive_sha256=sha256(target.read_bytes()).hexdigest(),
    rows=calls,
)
path = folder / "cost.json"
if path.exists():
    assert result == json.loads(path.read_bytes())
else:
    path.write_text(json.dumps(result, indent=2) + "\n")
print(result["total"])
