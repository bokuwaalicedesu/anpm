"""Fit a deterministic int8 task observer on labelled English clauses. No teacher required."""

import argparse
import base64
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time

# A small float64 matrix is faster on one OpenBLAS worker.
os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

from moc_task_router import FACETS, MODEL_PATH, SpanRouter, WORD, span_features

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "benchmarks/moc-task-facets-v1.json"
LESSONS = ROOT / "benchmarks/moc-task-span-lessons-v2.json"
MIXED = ROOT / "benchmarks/moc-task-compounds-v1.json"
STEPS, RATE, L2, THRESHOLD = 400, 1.0, 0.001, 0.55


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def literal_features(clause):
    words = ["#" if word[0].isdigit() else word for word in WORD.findall(clause.lower())]
    if not words:
        return set()
    terms = set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])} | {"^" + words[0]}
    if len(words) > 1:
        terms.add("^" + words[0] + " " + words[1])
    return terms


class LiteralSpanControl(SpanRouter):
    extract_features = staticmethod(literal_features)


def teach(rows, provenance, extract_features):
    encoded = [extract_features(row["prompt"]) for row in rows]
    vocab = sorted(set().union(*encoded))
    ids = {word: i for i, word in enumerate(vocab)}
    x = np.zeros((len(rows), len(vocab)), dtype=np.float64)
    y = np.zeros((len(rows), len(FACETS)), dtype=np.float64)
    for i, (row, words) in enumerate(zip(rows, encoded)):
        x[i, [ids[word] for word in words]] = 1
        y[i] = [label in row["labels"] for label in FACETS]
    weights = np.zeros((len(vocab), len(FACETS)))
    bias = np.zeros(len(FACETS))
    positives = y.sum(axis=0)
    balance = np.where(y != 0, .5 / positives, .5 / (len(rows) - positives))
    for _ in range(STEPS):
        error = (y - 1 / (1 + np.exp(-(x @ weights + bias)))) * balance
        weights += RATE * (x.T @ error - L2 * weights)
        bias += RATE * error.sum(axis=0)
    scales = np.max(np.abs(weights), axis=0) / 127
    quantized = np.rint(weights / scales).astype(np.int8)
    bank = {"schema":"moc-task-spans-v2", "facets":FACETS, "vocab":vocab,
            "threshold":THRESHOLD, "bias":bias.round(9).tolist(),
            "scales":scales.round(9).tolist(), "layout":"int8 head-major, per-head scale",
            "weights":base64.b64encode(quantized.T.tobytes()).decode(), "teaching":provenance}
    return (json.dumps(bank, separators=(",", ":"), sort_keys=True) + "\n").encode()


def added_rows(key):
    groups = json.loads(LESSONS.read_bytes())["groups"]
    return [{"prompt":clause, "labels":group["labels"]} for group in groups for clause in group.get(key, [])]


def audit_overlap(train, evaluated):
    """Ignore punctuation, word order and numerical substitutions for this overlap check."""
    def fingerprint(row):
        return frozenset(word for word in span_features(row["prompt"]) if " " not in word and not word.startswith("^"))
    if {fingerprint(r) for r in train}.intersection(fingerprint(r) for r in evaluated):
        raise ValueError("Teaching/evaluation normalized prompt overlap")


def score(held, router):
    rows = []
    for row in held:
        result = router.describe(row["prompt"])
        rows.append({"id":row["id"], "labels":row["labels"], "predicted":result["facets"],
                     "exact":set(row["labels"]) == set(result["facets"])})
    compounds = [r for r in rows if len(r["labels"]) >= 2]
    return {"exact":sum(r["exact"] for r in rows), "total":len(rows),
            "compound_exact":sum(r["exact"] for r in compounds), "compound_total":len(compounds),
            "rows":rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-output", type=Path, default=MODEL_PATH)
    parser.add_argument("--fit-report", type=Path, required=True)
    args = parser.parse_args()
    original = json.loads(ORIGINAL.read_bytes())
    initial = original["train"]
    expanded = [*initial, *added_rows("clauses")]
    augmented = [*expanded, *added_rows("short_clause_followup")]
    development = {"original30":original["test"], "published16":json.loads(MIXED.read_bytes())["fresh"]}
    audit_overlap(augmented, [r for suite in development.values() for r in suite])
    report = {"method":{"steps":STEPS, "rate":RATE, "l2":L2, "threshold":THRESHOLD,
                        "fusion":"union of independent clause labels", "openblas_threads":1,
                        "development":"Both previously scored suites informed development; scores are descriptive."},
              "inputs":{p.name:digest(p) for p in (ORIGINAL, MIXED, LESSONS)}, "attempts":[]}
    # Preserve the initial literal-feature pilot and the later held-constant ablations.
    attempts = [
        ("literal words on initial lessons", initial, LiteralSpanControl),
        ("literal words on additional clauses", expanded, LiteralSpanControl),
        ("content words on initial lessons", initial, SpanRouter),
        ("content words on additional clauses", expanded, SpanRouter),
        ("content words plus short command follow-up", augmented, SpanRouter),
    ]
    for name, rows, router_type in attempts:
        provenance = {"original_sha256": digest(ORIGINAL), "features": router_type.extract_features.__name__}
        if rows is not initial:
            provenance["lessons_sha256"] = digest(LESSONS)
            provenance["lesson_stage"] = "short" if rows is augmented else "expanded"
        start = time.perf_counter_ns()
        bank = teach(rows, provenance, router_type.extract_features)
        fit_ms = (time.perf_counter_ns() - start) / 1e6
        router = router_type(bank)
        metrics = {k:score(v, router) for k, v in development.items()}
        report["attempts"].append({"name":name, "examples":len(rows), "bank_bytes":len(bank),
                                   "weights_bytes":len(router.weights), "model_sha256":router.digest,
                                   "class_examples":dict(Counter(label for row in rows for label in row["labels"])),
                                   "vocabulary":len(router.ids), "fit_ms":fit_ms, "development":metrics})
        print(name, len(rows), round(fit_ms, 2), {k:(v["exact"], v["compound_exact"]) for k,v in metrics.items()})
        if rows is augmented:
            args.model_output.write_bytes(bank)
    args.fit_report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
