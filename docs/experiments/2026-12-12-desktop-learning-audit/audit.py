"""Export a bounded, reproducible audit of the December 12 desktop sequence."""
import collections
import datetime
import hashlib
import json
from pathlib import Path

LAST = "59be33b371894c81a11528073155bf5a"
JST = datetime.timezone(datetime.timedelta(hours=9))
SOURCE = Path.home() / ".local/state/anpm"
DEST = Path(__file__).resolve().parent


def digest(content):
    return hashlib.sha256(content).hexdigest()


def checkpoint(contract):
    if not contract:
        return None
    key = digest(json.dumps(contract, sort_keys=True, separators=(",", ":")).encode("ascii"))
    path = SOURCE / "pathways" / (key + ".apm")
    return {"contract_id": key, "checkpoint_seen_at_audit": path.is_file()}


def main():
    rows = []
    source = hashlib.sha256()
    excluded = 0
    for line in (SOURCE / "moc-runs.jsonl").open("rb"):
        source.update(line)
        record = json.loads(line)
        stamp = datetime.datetime.fromisoformat(record["created_at"]).astimezone(JST)
        if stamp.date() != datetime.date(2026, 12, 12):
            excluded += 1
            continue
        native = record.get("native") or {}
        admission = record.get("admission", {})
        answer = record["answer"]
        row = {k: record[k] for k in ("id", "created_at", "prompt", "variant", "clock_source", "route",
                                        "elapsed_ms", "prompt_rows", "decode_rows")}
        row.update(answer=answer if len(answer.encode()) < 200 else None,
                   answer_bytes=len(answer.encode()), answer_sha256=digest(answer.encode()),
                   teacher_id=native.get("id"), finish=native.get("finish_reason"),
                   admission=admission.get("decision"), reason=admission.get("reason") or record.get("reason"),
                   checkpoint=checkpoint(admission.get("contract")), observed_stages=[
                       {"stage": s["name"], "status": s["status"]} for s in record["stages"]])
        rows.append(row)
        if record["id"] == LAST:
            break
    if not rows or rows[-1]["id"] != LAST:
        raise ValueError("The expected final request is absent")
    wanted = {r["teacher_id"] for r in rows if r["teacher_id"]}
    kinds = {key: collections.Counter() for key in wanted}
    for line in (SOURCE / "native-events.jsonl").open("rb"):
        event = json.loads(line)
        request_id = event.get("request_id")
        if request_id in wanted:
            kinds[request_id][event["kind"]] += 1
    for row in rows:
        row["native_event_counts"] = dict(kinds.get(row["teacher_id"], {}))
    artifact = {"source": "moc-runs.jsonl prefix ending at " + LAST, "source_prefix_sha256": source.hexdigest(),
                "excluded_older_rows": excluded, "cutoff_jst": rows[-1]["created_at"], "rows": rows,
                "route_counts": dict(collections.Counter(r["route"] for r in rows)),
                "admission_counts": dict(collections.Counter(r["admission"] for r in rows))}
    (DEST / "desktop-traces.json").write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n")
    print(artifact["admission_counts"], artifact["route_counts"], len(rows), "requests")


if __name__ == "__main__":
    main()
