"""Fit the frozen six-head task observer and score every predetermined request."""

import argparse
import base64
from collections import Counter
from itertools import combinations
import hashlib
import json
from pathlib import Path
import statistics
import time

import numpy as np

from moc_task_router import FACETS, TaskRouter, features

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "benchmarks/moc-task-facets-v1.json"
CORPUS_SHA256 = "4d02a86935f357af0da4064981025d23b7918e481599a6dc23e2acc702758846"


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


MIX_SPEC = ROOT / "benchmarks/moc-task-compounds-v1.json"
MIX_SHA = "2865e7013e2e0206218dfd0de8ae6bdf4ddb5fa477c5e9f5c0ea508165468b41"


def compound_rows(train, spec):
    by_facet = {label:[row for row in train if row["labels"] == [label]] for label in FACETS}
    lessons = []
    for size in (2, 3):
        for group in combinations(range(len(FACETS)), size):
            if sum(group) % 3 == 0:
                continue
            labels = [FACETS[i] for i in group]
            for rep in range(spec["rows_per_combination"]):
                ordered = labels[rep % size:] + labels[:rep % size]
                clauses = []
                for j, facet in enumerate(ordered):
                    examples = by_facet[facet]
                    source = examples[(rep + sum(group) + 5*j) % len(examples)]
                    clauses.append(source["prompt"].rstrip(".?") + ".")
                text = spec["joins"][rep % len(spec["joins"])].join(clauses)
                lessons.append({"prompt":text,"labels":labels})
    assert len({r["prompt"] for r in lessons}) == len(lessons)
    return lessons


def fit(corpus, extra=()):
    train = [*corpus["train"], *extra]
    cfg = corpus["protocol"]
    vocab = sorted(set.union(*(features(r["prompt"]) for r in train)))
    ids = {word: i for i, word in enumerate(vocab)}
    x = np.zeros((len(train), len(vocab)))
    y = np.zeros((len(train), len(FACETS)))
    for i, row in enumerate(train):
        for feature in features(row["prompt"]):
            x[i, ids[feature]] = 1.
        for label in row["labels"]:
            y[i, FACETS.index(label)] = 1.
    pos = y.sum(axis=0)
    weights = np.zeros((len(vocab), len(FACETS)))
    bias = np.zeros(len(FACETS))
    balance = np.where(y != 0, .5 / pos, .5 / (len(train) - pos))
    for _ in range(cfg["steps"]):
        error = (y - 1 / (1 + np.exp(-(x @ weights + bias)))) * balance
        weights += cfg["rate"] * (x.T @ error - cfg["l2"] * weights)
        bias += cfg["rate"] * error.sum(axis=0)
    scales = np.max(np.abs(weights), axis=0) / 127
    quantized = np.rint(weights / scales).astype(np.int8)
    return encode({"schema":"moc-task-heads-v1","facets":FACETS,"vocab":vocab,
                   "threshold":cfg["threshold"],"corpus_sha256":CORPUS_SHA256,
                   **({"compound_spec_sha256":MIX_SHA} if extra else {}),
                   "scales":scales.round(9).tolist(),"bias":bias.round(9).tolist(),
                   "layout":"int8 head-major, per-head scale", "weights":base64.b64encode(quantized.T.tobytes()).decode()})


def metrics(rows, field):
    details = {}
    for label in FACETS:
        tp = sum(label in r["labels"] and label in r[field] for r in rows)
        fp = sum(label not in r["labels"] and label in r[field] for r in rows)
        fn = sum(label in r["labels"] and label not in r[field] for r in rows)
        details[label] = {"tp":tp,"fp":fp,"fn":fn,
                          "precision":tp/(tp+fp) if tp+fp else None,
                          "recall":tp/(tp+fn) if tp+fn else None}
    def group(selected):
        return {"rows":len(selected),
                "exact":sum(set(r[field]) == set(r["labels"]) for r in selected),
                "abstained":sum(not r[field] for r in selected)}
    return {"all":group(rows),
            "single":group([r for r in rows if len(r["labels"]) == 1]),
            "compound":group([r for r in rows if len(r["labels"]) > 1]),
            "other_or_underspecified":group([r for r in rows if not r["labels"]]),
            "per_label":details}


def observe(held, router):
    rows = []
    for row in held:
        observation = router.describe(row["prompt"])
        predicted = observation["facets"]
        single = [max(predicted, key=observation["scores"].get)] if predicted else []
        rows.append({**row, "predicted":predicted, "single_best":single,
                     "scores":observation["scores"], "exact":set(predicted) == set(row["labels"])})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-output", required=True, type=Path)
    ap.add_argument("--report-output", required=True, type=Path)
    ap.add_argument("--with-compounds", action="store_true", help="Run the frozen mixed-label follow-up.")
    args = ap.parse_args()
    raw = CORPUS.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CORPUS_SHA256:
        raise ValueError("Frozen corpus changed")
    data = json.loads(raw)
    train, held = data["train"], data["test"]
    assert set(r["family"] for r in train).isdisjoint(r["family"] for r in held)
    assert set(r["prompt"].casefold() for r in train).isdisjoint(r["prompt"].casefold() for r in held)
    assert all(len(r["labels"]) <= 1 for r in train)
    extra = []
    fresh = []
    if args.with_compounds:
        raw_spec = MIX_SPEC.read_bytes()
        if hashlib.sha256(raw_spec).hexdigest() != MIX_SHA:
            raise ValueError("Frozen follow-up protocol changed")
        spec = json.loads(raw_spec)
        extra, fresh = compound_rows(train,spec), spec["fresh"]
        assert {r["family"] for r in fresh}.isdisjoint(r["family"] for r in train+held)
        assert {r["prompt"].casefold() for r in train+extra}.isdisjoint(r["prompt"].casefold() for r in held+fresh)
    start = time.perf_counter_ns()
    model = fit(data, extra)
    fit_ms = (time.perf_counter_ns() - start) / 1e6
    args.model_output.write_bytes(model)
    router = TaskRouter(model)
    rows = observe(held, router)
    latencies = []
    for _ in range(20):
        for row in held:
            start = time.perf_counter_ns()
            router.describe(row["prompt"])
            latencies.append((time.perf_counter_ns() - start) / 1000)
    report = {"corpus_sha256":CORPUS_SHA256,"model_sha256":router.digest,
              "label_source":data["label_source"],"protocol":data["protocol"],
              "train_n":len(train)+len(extra),"training_combination_counts":dict(Counter(len(r["labels"]) for r in train+extra)),
              "heldout_n":len(held),"model_bytes":len(model),"int8_weight_bytes":len(router.weights),
              "vocabulary_size":len(router.ids),"fit_ms":fit_ms,"warm_timing_n":len(latencies),
              "warm_latency_median_us":statistics.median(latencies),
              "warm_latency_p95_us":float(np.quantile(latencies,.95)), "numpy_version":np.__version__,
              "results":metrics(rows,"predicted"),"single_best_control":metrics(rows,"single_best"),
              "misclassified_ids":[r["id"] for r in rows if not r["exact"]],"rows":rows}
    if fresh:
        base_model = TaskRouter(fit(data))
        base_rows = observe(fresh, base_model)
        new_rows = observe(fresh, router)
        report["mixed_protocol"] = spec["training"]
        report["additional_lessons"] = len(extra)
        report["original_model_sha256"] = base_model.digest
        report["fresh"] = {"baseline_metrics":metrics(base_rows,"predicted"),
                           "mixed_metrics":metrics(new_rows,"predicted"),
                           "single_best_control":metrics(new_rows,"single_best"), "rows":new_rows,
                           "original_rows":base_rows}
        for name, cases in (("reused_test_unseen_label_sets", rows), ("fresh_unseen_label_sets", new_rows)):
            known = {frozenset(r["labels"]) for r in extra}
            unseen = [r for r in cases if len(r["labels"]) > 1 and frozenset(r["labels"]) not in known]
            report[name] = {"ids":[r["id"] for r in unseen],"count":len(unseen),
                            "exact":sum(r["exact"] for r in unseen)}
    args.report_output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:report[k] for k in ("model_sha256","train_n","heldout_n","model_bytes","results",
                                             "single_best_control","warm_latency_median_us","warm_latency_p95_us")}))
if __name__ == "__main__":
    main()
