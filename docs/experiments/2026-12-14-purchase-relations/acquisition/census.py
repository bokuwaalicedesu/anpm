"""Count distinct original Inkling receipts for this acquisition, including failed lessons.

The published snapshot lets later readers rerun this with Python's standard
library alone. No teacher API or serving entry is imported.
"""

from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import sys
import tarfile

D = Path(__file__).resolve().parent
OUT = D / "study-native-census.json"
SNAPSHOT = D / "supplementary-native.tar.gz"
PERSONAL = Path.home() / ".local/state/anpm/pathways/purchase-role-evidence"
COHORT = {row["source_id"] for row in json.loads((D / "qualified.json").read_bytes())}
BUCKET = {
    "purchase-currency-notation.v1": "USD denominations",
    "purchase-relation-meaning.v1": "Purchase language and relationships",
    "purchase-role-natural-curriculum.v2": "Buyer identification and substitutions",
}
folders = [D, D.parent / "semantics", D.parent / "reader"]
reports = [json.loads(p.read_bytes()) for d in folders for p in d.glob("*ram*.json")]
reports = [r for r in reports if r.get("schema") == "anpm.memory-stop.v1"]
start = min(datetime.fromisoformat(x["started"]) for x in reports)
finish = max(datetime.fromisoformat(x["finished"]) for x in reports if x.get("finished"))


def native_record(raw):
    data = json.loads(raw)
    n = data.get("native") if isinstance(data, dict) else None
    if not isinstance(n, dict) or not n.get("id"):
        return None
    return n


def snapshot():
    temp = SNAPSHOT.with_suffix(".temporary")
    previous = {}
    if SNAPSHOT.exists():
        with tarfile.open(SNAPSHOT, "r:gz") as old:
            previous = {m.name: sha256(old.extractfile(m).read()).digest() for m in old if m.isfile()}
    with tarfile.open(temp, "w:gz") as archive:
        for program in BUCKET:
            for f in sorted((PERSONAL / program).rglob("*.json")):
                if program.endswith(".v2") and (
                    f.parent.name not in COHORT or f.parent.parent.name != "buyer-references"
                ):
                    continue
                raw = f.read_bytes()
                n = native_record(raw)
                if not n or not start <= datetime.fromisoformat(n["created_at"]) <= finish:
                    continue
                data = tarfile.TarInfo(str(f.relative_to(PERSONAL)))
                if data.name in previous and previous.pop(data.name) != sha256(raw).digest():
                    raise ValueError("Modified native receipt in profile: " + data.name)
                data.size = len(raw)
                archive.addfile(data, BytesIO(raw))
    if previous:
        raise ValueError("Previously archived calls are missing from the profile.")
    temp.replace(SNAPSHOT)


def records():
    for f in sorted((D / "work").glob("*/*.json")):
        raw = f.read_bytes()
        n = native_record(raw)
        if n:
            kind = (
                "Foreground requests" if f.stem == "foreground" else "Source annotations and interventions"
            )
            yield kind, n, str(f.relative_to(D)), sha256(raw).hexdigest()
    with tarfile.open(SNAPSHOT, "r:gz") as archive:
        for member in archive:
            if not member.isfile():
                continue
            raw = archive.extractfile(member).read()
            n = native_record(raw)
            program = member.name.split("/")[0]
            kind = "Wording by input role" if Path(member.name).name.startswith("slot-") else BUCKET[program]
            yield kind, n, SNAPSHOT.name + "/" + member.name, sha256(raw).hexdigest()


def summarize(rows):
    def total(k):
        return sum(x[k] for x in rows)

    return dict(
        calls=len(rows),
        prefill_positions=total("prefill"),
        decode_positions=total("decode"),
        positions=total("prefill") + total("decode"),
        sampled_tokens=total("sampled"),
        cached_prompt_positions=total("cache"),
        summed_call_ms=round(total("ms"), 3),
        summed_prefill_ms=round(total("engine_prefill_ms"), 3),
        summed_decode_ms=round(total("engine_decode_ms"), 3),
        incomplete=sum(r["finish"] != "eos" for r in rows),
    )


if not SNAPSHOT.exists() or "--refresh" in sys.argv[1:]:
    snapshot()
seen = set()
grouped = defaultdict(list)
rows = []
for category, n, source, digest in records():
    uid = n["id"]
    if uid in seen:
        continue
    seen.add(uid)
    assert start <= datetime.fromisoformat(n["created_at"]) <= finish, source
    assert n["route"] == "inkling", source
    timings = n["engine_timings"]
    assert all(k in timings for k in ("cache_n", "prompt_ms", "predicted_ms", "predicted_n")), source
    i, o = n["prompt_rows"], n["decode_rows"]
    assert n.get("usage", dict(input=i, output=o))["input"] == i, source
    assert n.get("usage", dict(input=i, output=o))["output"] == o, source
    row = dict(
        native_id=uid,
        category=category,
        created=n["created_at"],
        prefill=i,
        decode=o,
        sampled=timings["predicted_n"],
        cache=timings["cache_n"],
        ms=n["elapsed_ms"],
        engine_prefill_ms=timings["prompt_ms"],
        engine_decode_ms=timings["predicted_ms"],
        finish=n["finish_reason"],
        receipt=source,
        sha256=digest,
    )
    rows.append(row)
    grouped[category].append(row)
local = json.loads((D / "native-costs.json").read_bytes())
assert {x["id"] for x in local["requests"]} == {
    x["native_id"] for x in rows if x["receipt"].startswith("work/")
}
assert all(grouped.get(c) for c in BUCKET.values())
totals = dict(
    all=summarize(rows), background=summarize([x for x in rows if x["category"] != "Foreground requests"])
)
categories = {k: summarize(v) for k, v in grouped.items()}
export = dict(
    included="New coaching, lexical, denomination and buyer evidence only. Failed and successful reads retained.",
    excluded="Earlier curriculum, evaluation controls, route timings and subsequent experiments.",
    archive_sha256=sha256(SNAPSHOT.read_bytes()).hexdigest(),
    cohort_sha256=sha256((D / "qualified.json").read_bytes()).hexdigest(),
    first_receipt=min(x["created"] for x in rows),
    last_receipt=max(x["created"] for x in rows),
    totals=totals,
    categories=categories,
    requests=rows,
)
OUT.write_text(json.dumps(export, ensure_ascii=False, indent=2) + "\n")
print(totals)
for k, v in categories.items():
    print(k, v["calls"], v["prefill_positions"], v["decode_positions"], v["positions"], v["summed_call_ms"])
