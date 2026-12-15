"""Aggregate the four frozen Phase 3 windows, preserving original review decisions."""
from collections import Counter
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text())


def main():
    here = Path(__file__).resolve().parent
    folders = [here.parent / "2026-12-13-phase3-after-scope", here,
               here / "continued", here / "prospective"]
    windows = [read(folder / "batch-summary.json") for folder in folders]
    runs = [read(folder / "batch/results.json") for folder in folders]
    rows = [row for run in runs for row in run["rows"]]
    if [row["ordinal"] for row in rows] != list(range(49, 81)):
        raise ValueError("Expected each ordinal from 49 to 80 once in stream order.")
    if len({row["source_id"] for row in rows}) != len(rows):
        raise ValueError("Repeated source prompt in the frozen windows.")
    result = {
        "first": 49, "last": 80, "prompts": len(rows),
        "original_routes": dict(Counter(row["route"] for row in rows)),
        "original_finishes": dict(Counter(row["finish"] for row in rows)),
        "primary_reviews": dict(Counter(row["review"]["decision"] for row in rows)),
        "primary_domain_nominations": dict(Counter(
            row["review"].get("proposed_domain") or "unspecified" for row in rows)),
        "followups": dict(Counter(record["decision"] for run in runs for record in run["followups"])),
        "foreground_positions": sum(window["foreground_positions"] for window in windows),
        "summed_foreground_seconds": sum(window["answer_seconds"] for window in windows),
        "summed_primary_wait_seconds": sum(window["primary_review_wait_seconds"] for window in windows),
        "ram_floor_percent": 10,
        "minimum_available_percent": {
            key: min(window["ram"]["minimum_percent"][key] for window in windows)
            for key in ("linux", "windows_host")
        },
        "fresh_immediately_after_each_window": [window["offline_routes"] for window in windows],
        "joint_offline_evaluations": {},
    }
    combined = read(here / "fresh-49-80.json")
    frozen = [case for folder in folders for case in read(folder / "fresh.json")]
    if combined != frozen:
        raise ValueError("The combined panel differs from the four original panel freezes.")
    for path in sorted(here.glob("offline-49-80-*.json")):
        receipt = read(path)
        if [row["case"] for row in receipt["rows"]] != frozen or receipt["socket_attempts"]:
            raise ValueError(f"Unexpected panel or teacher connection in {path.name}.")
        result["joint_offline_evaluations"][path.name] = {
            "routes": dict(Counter(row["status"] for row in receipt["rows"])),
            "served": [{key: row[key] for key in ("answer", "ms")} | {"ordinal": row["case"]["ordinal"]}
                       for row in receipt["rows"] if row["status"] == "local"],
            "network_attempts": len(receipt["socket_attempts"]),
        }
    (here / "final-summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
