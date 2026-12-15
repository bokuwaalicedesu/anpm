"""Qualify local teacher contrasts, publish compact retail evidence and replay development cases."""

import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from time import perf_counter_ns

from moc_curriculum import write_durable
from moc_offer_scope import ScopeModel
from moc_retail_context import RetailContextModel, read
from moc_ram_guard import require_headroom
from moc_training_supervisor import training_cli

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-context-composition/retail"
TRAIN = ROOT / "benchmarks/context-composition/retail-train-v1.json"
PRIOR = ROOT / "docs/experiments/2026-12-07-offer-scope/scope.bin"
TRAIN_SHA = "749b780778917b55676403744cb9985378da2d58d48fe5aa5ee1488224e7ed08"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def checked(row, raw, identity):
    if (
        raw["identity"] != identity
        or raw["case_id"] != row["id"]
        or raw["family"] != row["family"]
        or raw["prompt"] != row["prompt"]
        or raw["route"] != "inkling"
        or raw["finish_reason"] != "eos"
        or not raw["id"]
        or not raw["decode_rows"]
        or not raw["prompt_rows"]
    ):
        raise ValueError("No independent untruncated matching observation")
    parsed = read(row["prompt"])
    reply = json.loads(raw["answer"])
    if set(reply) != {"target", "scope", "exception", "applies", "price"}:
        raise ValueError("Incomplete evidence schema")
    for k in ("target", "scope", "exception", "applies"):
        if reply[k] != row[k]:
            raise ValueError(f"Teacher {k}={reply[k]!r}; independent lesson specifies {row[k]!r}")
    if reply["target"] != parsed["priced_item"]:
        raise ValueError("The independently requested target is not grounded in the parser")
    excluded = [r["target"] for r in parsed["relations"] if r["relation"] == "excludes"]
    if excluded != ([] if reply["exception"] == "none" else [reply["exception"]]):
        raise ValueError("The parser exception does not reproduce the grounded teacher exception")
    if (reply["scope"] == "all") != (parsed["signature"][0] == "all"):
        raise ValueError("Disagreement on the scope universe")
    for k in ("target", "exception"):
        if (
            reply[k] != "none"
            and reply[k] not in row["prompt"].lower().split()
            and not any(x.rstrip(".,?!") == reply[k] for x in row["prompt"].lower().split())
        ):
            raise ValueError(f"Ungrounded {k}")
    base = Fraction(parsed["bindings"]["base"])
    rate = Fraction(parsed["bindings"]["rate"])
    reference = base * (1 - rate / 100) if row["applies"] == "yes" else base
    if Fraction(str(reply["price"])) != reference or Fraction(row["price"]) != reference:
        raise ValueError("Price differs from independently recomputed amount")
    return dict(
        id=row["id"],
        family=row["family"],
        signature=parsed["signature"][:2],
        label=row["applies"],
        prompt_sha256=sha256(row["prompt"].encode()).hexdigest(),
        answer_sha256=sha256(raw["answer"].encode()).hexdigest(),
        teacher_id=raw["id"],
        fixed_inputs=[parsed["priced_item"], str(base), str(rate), parsed["bindings"]["unit"]],
    )


def build(train, folder, prior):
    identity = json.loads((folder / "identity.json").read_bytes())
    policy_file = Path(__file__).with_name("teach-retail-context.py")
    if (
        digest(TRAIN) != TRAIN_SHA
        or identity["train_sha256"] != TRAIN_SHA
        or identity["policy_sha256"] != sha256(run_path(str(policy_file))["POLICY"].encode()).hexdigest()
    ):
        raise ValueError("Curriculum or teacher policy differs from frozen acquisition")
    model = RetailContextModel(ScopeModel.load(prior))
    sources, rows, seen = [], [], set()
    positions = 0
    for row in train:
        raw = json.loads((folder / "observations" / (row["id"] + ".json")).read_bytes())
        if raw["id"] in seen:
            raise ValueError("Teacher request reused")
        seen.add(raw["id"])
        positions += raw["positions"]
        result = dict(id=row["id"], positions=raw["positions"], teacher_id=raw["id"])
        try:
            receipt = checked(row, raw, identity)
            sources.append(receipt)
            result.update(status="qualified", receipt=receipt)
        except (KeyError, ValueError) as exc:
            result.update(status="rejected", reason=str(exc))
        rows.append(result)
    # Matched fixed quantity, product, unit and rate; require replicated evidence
    # from two independent product families before transferring a scope state.
    candidates = defaultdict(list)
    for src in sources:
        for contrast in sources:
            if (
                src["family"] == contrast["family"]
                and src["fixed_inputs"] == contrast["fixed_inputs"]
                and src["label"] != contrast["label"]
                and sum(a != b for a, b in zip(src["signature"], contrast["signature"], strict=True)) == 1
            ):
                key = (*src["signature"], src["label"])
                candidates[key].append((src["family"], src["prompt_sha256"], contrast["prompt_sha256"]))
    for key, evidence in candidates.items():
        if len({family for family, _, _ in evidence}) >= 2:
            model.rules[key] = {(a, b) for _, a, b in evidence}
    return model, dict(
        rows=rows,
        training_positions=positions,
        qualified=len(sources),
        rejected=len(rows) - len(sources),
        learned_states=[
            dict(membership=m, exception=e, label=l, pairs=len(v))
            for (m, e, l), v in sorted(model.rules.items())
        ],
        inherited_states=len(model.inherited.rules),
        inherited_sha256=digest(prior),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=STUDY)
    args = parser.parse_args()
    require_headroom()
    model, report = build(json.loads(TRAIN.read_bytes())["examples"], args.study, PRIOR)
    dest = args.study / "retail.bin"
    model.dump(dest)
    model = RetailContextModel.load(dest)
    write_durable(args.study / "qualification.json", report)
    dev = json.loads((ROOT / "benchmarks/offer-scope/holdout-v1.json").read_bytes())["cases"]
    rows = []
    for case in dev:
        start = perf_counter_ns()
        prediction = model.predict(case["prompt"])
        elapsed = (perf_counter_ns() - start) / 1e6
        b = prediction["bindings"]
        amount = Fraction(b["base"]) * (1 - Fraction(b["rate"]) / 100) if b else None
        expected = case["expected"]
        ok = (
            amount == Fraction(expected["amount"]) and all(b[k] == expected[k] for k in b)
            if expected and b
            else expected is b
        )
        rows.append(
            dict(
                id=case["id"],
                should_serve=bool(expected),
                serve=prediction["serve"],
                correct=ok,
                router_cpu_ms=elapsed,
                reason=prediction["reason"],
            )
        )
    write_durable(
        args.study / "development.json",
        dict(source="Prior published panel, now development only", rows=rows),
    )
    print(
        f"Qualified {report['qualified']}/{len(report['rows'])}; {len(model.rules)} new signatures. "
        f"Development {sum(r['correct'] for r in rows)}/{len(rows)}; {dest.stat().st_size} bytes."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(training_cli(main, __file__))
