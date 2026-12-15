"""Index native teacher receipts by unique call ID, including rejected attempts."""

import json, sys, hashlib, tarfile
from pathlib import Path
from collections import defaultdict

D = Path(__file__).resolve().parent
base = Path.home() / ".cache/anpm/study/2026-12-14-event-scope"
dest = D / "native.tar.gz"


def load(p):
    return json.loads(p.read_bytes())


if sys.argv[1] == "archive":
    if dest.exists():
        with tarfile.open(dest) as prior:
            assert not prior.getmembers(), "A completed archive already exists"
    staged = dest.with_suffix(".partial")
    stores = [Path(p).expanduser().resolve() for p in sys.argv[2:]]
    with tarfile.open(staged, "w:gz", compresslevel=6) as t:
        for s in stores:
            s.relative_to(base)
            for p in sorted((s / "event-order.v1").rglob("*.json")):
                t.add(p, arcname=str(Path(s.name) / p.relative_to(s)))
        t.add(D / "source.json", arcname="foreground.json")
        for p in D.glob("*worker*.json"):
            t.add(p, arcname="review/" + p.name)
    staged.replace(dest)
with tarfile.open(dest, "r:gz") as t:
    calls = {}
    for f in t.getmembers():
        a = json.loads(t.extractfile(f).read())
        n = a["request"]["native"] if f.name == "foreground.json" else a.get("native")
        if n:
            uid = n["id"]
            sig = (n["prompt_rows"], n["decode_rows"], n["elapsed_ms"])
            kind = "foreground" if f.name == "foreground.json" else "lesson"
            if uid in calls:
                assert sig == tuple(calls[uid][k] for k in ("p", "d", "ms"))
            else:
                calls[uid] = dict(kind=kind, p=sig[0], d=sig[1], ms=sig[2], file=f.name)
        elif "feedback" in a:
            for p in a["feedback"].get("probes", []):
                calls.setdefault(
                    p["request_id"],
                    dict(
                        kind="domain",
                        p=p["prompt_positions"],
                        d=p["decode_positions"],
                        ms=p["elapsed_ms"],
                        file=f.name,
                    ),
                )
tally = dict(
    calls=len(calls),
    prompt=sum(x["p"] for x in calls.values()),
    decode=sum(x["d"] for x in calls.values()),
    sum_seconds=round(sum(x["ms"] for x in calls.values()) / 1000, 3),
)
tally["positions"] = tally["prompt"] + tally["decode"]
summary = dict(
    summary=tally, sha256=hashlib.sha256(dest.read_bytes()).hexdigest(), receipts=calls
)
if sys.argv[1] == "archive":
    (D / "cost.json").write_text(json.dumps(summary, indent=2) + "\n")
else:
    assert summary == load(D / "cost.json")
print(tally)
