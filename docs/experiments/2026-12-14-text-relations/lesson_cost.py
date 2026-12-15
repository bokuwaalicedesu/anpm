"""Recount metered calls from the public experiment archive. Create it once from study evidence."""

import tarfile, json, sys, hashlib
from pathlib import Path

D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
kind = sys.argv[1]
assert kind in ("isolation", "comparison")
R = D / kind
source = C / ("nominate-fourth" if kind == "isolation" else "comparison")
pack = R / "inkling.tar.gz"
if not pack.exists():
    with tarfile.open(pack, "w:gz") as z:
        for p in sorted((source / "actor-projection.v1").rglob("*.json")):
            z.add(p, str(p.relative_to(source)))
        if kind == "comparison":
            z.add(R / "foreground.json", "foreground.json")
            z.add(R / "worker.json", "worker.json")
            for p in (source / "router-teaching-v1/done").glob("*.json"):
                z.add(p, "jobs/" + p.name)
        else:
            for glob in ["P??.json", "decision-*.json"]:
                for p in sorted((D / "coaching").glob(glob)):
                    z.add(p, p.name)
rows = {}
with tarfile.open(pack, "r:gz") as z:
    for path in z.getnames():
        record = json.loads(z.extractfile(path).read())
        name = Path(path).name
        if name == "source.json" or name.startswith("P") or name == "foreground.json":
            n = record.get("source", record.get("request"))["native"]
            tag = "foreground"
        elif isinstance(record.get("native"), dict):
            n = record["native"]
            tag = (
                "isolated checks"
                if name.startswith("solo-")
                else "narrow recheck"
                if name.startswith("narrow-")
                else "extensions"
                if name.startswith("additional-")
                else "build readers"
            )
        elif name.startswith("decision-") or path.startswith("jobs/"):
            for probe in record.get("probes", ()):
                assert probe["request_id"] not in rows
                rows[probe["request_id"]] = dict(
                    path=path,
                    tag="domain nominations",
                    p=probe["prompt_positions"],
                    d=probe["decode_positions"],
                    elapsed_ms=probe["elapsed_ms"],
                )
            continue
        else:
            continue
        assert n["id"] not in rows and n["teacher_provider"] == "Inkling 2 Mini"
        rows[n["id"]] = dict(
            path=path,
            tag=tag,
            p=n["prompt_rows"],
            d=n["decode_rows"],
            elapsed_ms=round(n["elapsed_ms"], 3),
            cached=n["engine_timings"]["cache_n"],
        )


def totals(selected):
    return dict(
        calls=len(selected),
        prompt=sum(r["p"] for r in selected),
        decode=sum(r["d"] for r in selected),
        positions=sum(r["p"] + r["d"] for r in selected),
        sum_request_s=round(sum(r["elapsed_ms"] for r in selected) / 1000, 3),
    )


summary = {
    k: totals([r for r in rows.values() if r["tag"] == k])
    for k in sorted({r["tag"] for r in rows.values()})
}
summary["all"] = totals(list(rows.values()))
print(summary)
file = R / "cost.json"
result = dict(
    summary=summary, rows=rows, sha=hashlib.sha256(pack.read_bytes()).hexdigest()
)
if file.exists():
    assert result == json.loads(file.read_text())
else:
    file.write_text(json.dumps(result, indent=2) + "\n")
