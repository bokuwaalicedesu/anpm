"""Score both serialized routers on the same prespecified independent task-facet probes."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import re
import runpy
import sys

import moc_task_router as runtime


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "benchmarks/moc-task-independent-v1.json"
FIXTURE_SHA = "e07292b9877bdf580b3171cfe8cb4bb39e92b193da4ee9aad030540871c64d71"
BASELINE = ROOT / "benchmarks/moc-task-heads-mixed-v1.json"
BASELINE_SHA = "0f8e1c6c4d0213c74baaeed1f531affcafe2ef947d9eb8fac9928fb90670ea26"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def checked_bytes(path, expected):
    data = path.read_bytes()
    actual = sha256(data)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path}: expected {expected}, observed {actual}")
    return data


def source_name(path):
    return str(path.resolve().relative_to(ROOT))


def read_fixture():
    fixture = json.loads(checked_bytes(FIXTURE, FIXTURE_SHA))
    cases = fixture["cases"]
    if len({row["id"] for row in cases}) != len(cases):
        raise ValueError("Duplicate probe ID")
    if Counter(row["group"] for row in cases) != dict.fromkeys(("primary", "single", "negative", "contrast"), 6):
        raise ValueError("Probe groups differ from the locked study")
    facets = fixture["facets"]
    if set(facets) != set(runtime.FACETS):
        raise ValueError("Facet contract changed")
    for row in cases:
        expected = row["expected"]
        if len(set(expected)) != len(expected) or set(expected) - set(facets):
            raise ValueError(f"Invalid label set for {row['id']}")
    return fixture


def summarize(rows):
    return {
        "total": len(rows),
        "exact": sum(row["exact"] for row in rows),
        "abstained": sum(row["abstained"] for row in rows),
        "false_abstentions": sum(row["abstained"] and bool(row["expected"]) for row in rows),
        "correct_abstentions": sum(row["abstained"] and not row["expected"] for row in rows),
        "negative_false_positives": sum(not row["abstained"] and not row["expected"] for row in rows),
    }


def facet_metrics(rows, label):
    tp = sum(label in row["expected"] and label in row["predicted"] for row in rows)
    fp = sum(label not in row["expected"] and label in row["predicted"] for row in rows)
    fn = sum(label in row["expected"] and label not in row["predicted"] for row in rows)
    return {
        "expected": tp + fn, "predicted": tp + fp, "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
    }


def score(fixture, model_path, model_hash, build_router):
    data = checked_bytes(model_path, model_hash)
    router = build_router(data)
    rows = []
    observations = []
    facets = fixture["facets"]
    for case in fixture["cases"]:
        observed = router.describe(case["text"])
        observations.append(observed)
        if observed["model_sha256"] != model_hash:
            raise ValueError("The router used different weights from the pinned artifact")
        expected = set(case["expected"])
        predicted = set(observed["facets"])
        if predicted - set(facets) or len(observed["facets"]) != len(predicted):
            raise ValueError("Router returned invalid facets")
        if observed["abstained"] != (not predicted):
            raise ValueError("Inconsistent abstention")
        rows.append({
            **case, "predicted": [label for label in facets if label in predicted],
            "missing": [label for label in facets if label in expected - predicted],
            "extra": [label for label in facets if label in predicted - expected],
            "exact": predicted == expected, "abstained": observed["abstained"],
            "scores": observed["scores"],
        })
    observations_sha = sha256(json.dumps(observations, sort_keys=True, separators=(",", ":")).encode())
    groups = dict.fromkeys(row["group"] for row in rows)
    return {
        "model": source_name(model_path), "model_sha256": model_hash, "model_bytes": len(data),
        "observations_sha256": observations_sha, "overall": summarize(rows),
        "groups": {group: summarize([r for r in rows if r["group"] == group]) for group in groups},
        "by_facet": {label: facet_metrics(rows, label) for label in facets},
        "cases": rows,
    }


def overlap_checks(train, probes):
    def tokens(text):
        return tuple(re.findall(r"[a-z]+|[0-9]+", text.casefold()))

    def content_bag(text):
        return frozenset(word for word in runtime.span_features(text)
                         if " " not in word and not word.startswith("^"))

    def matches(key):
        seen = {key(row["prompt"]) for row in train}
        return [probe["id"] for probe in probes if key(probe["text"]) in seen]

    return {
        "training_rows": len(train),
        "lowercase_word_and_number_sequence_collisions": matches(tokens),
        "content_word_bag_collisions": matches(content_bag),
    }


def audit(fixture, runs):
    # The original v1 source and bank were copied before the candidate was frozen.
    # Its complete describe() return values matched the v1 compatibility reader.
    original_runtime = "0e663f165d7014ea5624280f7ff8a27b792fd7f6f5c66eaaac391a960a5206da"
    original_observations = "a23a0efcfb28b94793b1688db390eaa77772bc129a7b724335107bbf99f31d35"
    if runs["baseline"]["observations_sha256"] != original_observations:
        raise ValueError("Legacy observations differ from the original v1 inference implementation")

    legacy = runpy.run_path(str(ROOT / "scripts/bench-task-router.py"))
    candidate = runpy.run_path(str(ROOT / "scripts/train-task-spans.py"))
    original = json.loads(candidate["ORIGINAL"].read_bytes())["train"]
    compound_spec = json.loads(candidate["MIXED"].read_bytes())
    trained = {
        "baseline": original + legacy["compound_rows"](original, compound_spec),
        "candidate": original + candidate["added_rows"]("clauses") + candidate["added_rows"]("short_clause_followup"),
    }
    overlaps = {name: overlap_checks(train, fixture["cases"]) for name, train in trained.items()}
    for name, result in overlaps.items():
        collisions = set(result["content_word_bag_collisions"])
        result["excluding_content_bag_collisions"] = summarize(
            [row for row in runs[name]["cases"] if row["id"] not in collisions])
    return {
        "historical_runtime_sha256": original_runtime,
        "historical_v1_observations_sha256": original_observations,
        "training_overlap_checks": overlaps,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-sha256", required=True, help="SHA-256 recorded at model freeze")
    parser.add_argument("--runtime-sha256", required=True, help="SHA-256 of the frozen inference source")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    checked_bytes(Path(runtime.__file__), args.runtime_sha256)
    fixture = read_fixture()
    report = {
        "schema": "anpm.router-independent-results.v1",
        "locked_utc": fixture["locked_utc"], "evaluated_utc": datetime.now(timezone.utc).isoformat(),
        "fixture": source_name(FIXTURE), "fixture_sha256": FIXTURE_SHA, "facets": fixture["facets"],
        "protocol": {key: fixture[key] for key in ("design", "annotation", "primary_metric")},
        "runtime": source_name(Path(runtime.__file__)), "runtime_sha256": args.runtime_sha256,
        "scorer": source_name(Path(__file__)), "scorer_sha256": sha256(Path(__file__).read_bytes()),
        "environment": {"platform": platform.platform(), "python": sys.version},
        "runs": {
            "baseline": score(fixture, BASELINE, BASELINE_SHA, runtime.TaskRouter),
            "candidate": score(fixture, runtime.MODEL_PATH, args.candidate_sha256, runtime.SpanRouter),
        },
    }
    report["checks"] = audit(fixture, report["runs"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, run in report["runs"].items():
        print(name, "primary", run["groups"]["primary"], "all cases", run["overall"])


if __name__ == "__main__":
    main()
