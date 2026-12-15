"""Rebuild the incremental coaching bill from hash-checked receipts. Standard library only."""
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import sys

D = Path(__file__).resolve().parent
previous = json.loads((D.parents[1] / "2026-12-14-purchase-relations/acquisition/study-native-census.json").read_bytes())
seen = {r["native_id"] for r in previous["requests"]}
seen.update(x["native_id"] for x in json.loads((D.parent/"teaching/incremental-cost.json").read_bytes())["requests"])
seen.update(x["native_id"] for x in json.loads((D.parent/"recovery/incremental-cost.json").read_bytes())["requests"])
intervals = []
for path in D.glob("teaching-ram*.json"):
    guard = json.loads(path.read_bytes())
    intervals.append(tuple(datetime.fromisoformat(guard[k]) for k in ("started", "finished")))
cases = defaultdict(list)
groups = defaultdict(list)
rows = []

def total(entries):
    def count(k):
        return sum(r[k] for r in entries)
    return dict(calls=len(entries), positions=count("prefill")+count("decode"),
                prompt_positions=count("prefill"), decode_positions=count("decode"),
                cached_positions=count("cache"), sampled_tokens=count("samples"),
                elapsed_ms=round(count("elapsed_ms"), 3),
                unfinished=sum(r["finish"] != "eos" for r in entries))

for case in json.loads((D/"inputs.json").read_bytes()):
    summary = json.loads((D / case / "summary.json").read_bytes())
    manifest = {D / case / "delta" / f: h for f,h in summary["changed"].items()}
    manifest[D / case / "foreground.json"] = summary["foreground"]
    for f,h in sorted(manifest.items()):
        raw = f.read_bytes()
        assert sha256(raw).hexdigest() == h
        data = json.loads(raw)
        n = data.get("native") if isinstance(data,dict) else None
        if not n:
            continue
        assert any(start <= datetime.fromisoformat(n["created_at"]) <= finish for start,finish in intervals)
        assert n["route"] == "inkling" and n["id"] not in seen, f
        seen.add(n["id"])
        kind = "foreground" if f.name == "foreground.json" else "background"
        t = n["engine_timings"]
        r = dict(case=case, kind=kind, receipt=str(f.relative_to(D)), native_id=n["id"],
                 sha256=h, prefill=n["prompt_rows"], decode=n["decode_rows"],
                 cache=t["cache_n"], samples=t["predicted_n"], elapsed_ms=n["elapsed_ms"],
                 finish=n["finish_reason"])
        groups[kind].append(r)
        cases[case].append(r)
        rows.append(r)
by_case = {k:total(v) for k,v in cases.items()}
by_kind = {k:total(v) for k,v in groups.items()}
all_calls = total(rows)
report = dict(all=all_calls, by_case=by_case, by_kind=by_kind, requests=rows)
target = D / "incremental-cost.json"
if "--verify" in sys.argv:
    assert json.loads(target.read_bytes()) == report
else:
    target.write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps([all_calls,by_kind,by_case],indent=2))
