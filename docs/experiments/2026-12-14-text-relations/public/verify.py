"""Cross-check the frozen, disconnected public panels and control decisions."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parent
WINDOWS = ("194-201", "202-209")
MAPPING = (("repeat", "repeat-"), ("fresh", ""), ("controls", "controls-"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def inspect(moment):
    observations = {name: [] for name, _ in MAPPING}
    evidence = {}
    stores = {}
    for directory in WINDOWS:
        sub = ROOT / directory
        for text in (sub / "freeze.sha256").read_text().splitlines():
            expected, filename = text.split()
            assert sha(sub / filename) == expected, filename
        chk = sub / f"checkpoint-{moment}.json"
        info = load(chk)
        assert not info["memory"]["checkpoint_errors"]
        evidence[str(chk.relative_to(ROOT))] = sha(chk)
        stores[directory] = {
            key: info["memory"][key] for key in (
                "resident_records", "resident_bytes", "checkpoint_bytes",
                "checkpoint_records", "scene_checkpoint_bytes", "graph_nodes", "graph_edges",
            )
        }
        for panel, prefix in MAPPING:
            frozen = sub / (panel + ".json")
            result = sub / (prefix + moment + ".json")
            statuses = load(result)
            assert statuses["store"] == info["snapshot"]
            assert statuses.get("network_namespace") and statuses["socket_attempts"] == []
            assert statuses["panel_sha256"] == sha(frozen)
            assert load(frozen) == [r["case"] for r in statuses["rows"]]
            evidence[str(result.relative_to(ROOT))] = sha(result)
            for record in statuses["rows"]:
                assert not record["prompt_rows"] and not record["decode_rows"]
                assert record["status"] in ("local", "deferred")
                if record["status"] == "deferred":
                    assert not record["answer"]
                    assert any(
                        "teacher is disabled" in str(stage["details"].get("error", "")).lower()
                        for stage in record["stages"] if "details" in stage
                    )
                observations[panel].append(record)
    for group, rows in observations.items():
        assert len(rows) == (8 if group == "controls" else 16)
    summary = {
        group: {
            "observations": len(rows),
            "status": dict(Counter(r["status"] for r in rows)),
            "median_ms": round(median(r["ms"] for r in rows), 3),
            "local_answers_for_review": [
                {"ordinal": r["case"]["ordinal"], "answer": r["answer"], "variant": r["variant"]}
                for r in rows if r["status"] == "local"
            ],
        }
        for group, rows in observations.items()
    }
    output = dict(sockets=0, teacher_positions=0, summary=summary, stores=stores, evidence=evidence)
    path = ROOT / (moment + "-checks.json")
    if "--save" in sys.argv and not path.exists():
        path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    assert output == load(path)
    print(moment, json.dumps(summary))


def main():
    pre = load(ROOT / "preflight.json")
    assert pre["start"] == 194 and pre["through"] == 209 and pre["eligible"] == 16
    measured = load(ROOT / "measured.json")["summary"]
    assert measured["sources"] == 16
    assert all(pct > 10 for pct in measured["minimum_available_percent"].values())
    assert measured["unassigned"] == []
    known = {
        hashlib.sha256(row["prompt"].encode()).hexdigest()
        for batch in WINDOWS for panel in ("controls", "fresh")
        for row in load(ROOT / batch / (panel + ".json"))
    }
    native = [
        load(p) for batch in WINDOWS
        for p in sorted((ROOT / batch / "native").glob("*.json"))
    ]
    assert len(known) == 24
    assert len(native) == len({r["id"] for r in native})
    assert not known.intersection(r["question_sha256"] for r in native)
    assert len(native) == measured["charges"]["all"]["calls"]
    for moment in ["before", "after"] + (["activated"] if "--activated" in sys.argv else []):
        inspect(moment)


if __name__ == "__main__":
    main()
