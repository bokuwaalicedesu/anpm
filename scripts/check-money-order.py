"""A post-training type-only planner can run two syntactically valid but distinct orders."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from moc_money_composition import contract, cents, evaluate, serve
from moc_ram import RamAdmissions


def fingerprint(store):
    return {path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in store.path.glob("*.apm")}


def audit(store):
    orders = (("flat_fee", "discount"), ("discount", "flat_fee"))
    graphs = {op: store.lookup(contract(op)) for op in orders[0]}
    if not all(graphs.values()):
        raise ValueError("Both teacher-qualified pathways must already be present")
    before = fingerprint(store)
    rows = []
    calibration_survivors = []
    for fee, expected in (("0", "90.00"), ("8", "96.00")):
        inputs = {"base": "120", "flat_fee": fee, "discount": "25"}
        runs = []
        for order in orders:
            total = Fraction(inputs["base"])
            intermediates = []
            for op in order:
                total, _, _ = evaluate(graphs[op]["graph"], total, Fraction(inputs[op]), op)
                intermediates.append(cents(total))
            matches = cents(total) == expected
            runs.append({"order": order, "intermediate_and_result": intermediates,
                         "matches_fee_first_observation":matches})
        prompt = f"A purchase starts at USD 120. Add a fixed handling fee of USD {fee}, then apply a 25% discount. What is the final total?"
        execution = serve(store, prompt)
        unordered = serve(store, prompt.replace(", then ", " and "))
        if not execution["accepted"] or unordered["accepted"] or execution["total"] != expected:
            raise ValueError("Expected explicit order to bind and unspecified order to abstain")
        survivors = [tuple(run["order"]) for run in runs if run["matches_fee_first_observation"]]
        calibration_survivors.append(len(survivors))
        rows.append({"inputs":inputs,"fee_first_observation_USD":expected,"type_compatible":len(orders),
                     "matching_observation":len(survivors),"alternatives":runs,
                     "explicitly_bound_order":[p["operation"] for p in execution["pathways"]],
                     "unordered_abstention":unordered["reason"]})
    after = fingerprint(store)
    if calibration_survivors != [2,1] or before != after:
        raise ValueError("Composition ambiguity or checkpoint-reuse check failed")
    return {"schema":"anpm.order-audit.v1","method":"Execute both legal permutations of two distinct recovered Money-to-Money pathways once. Only this diagnostic executes rejected alternatives. The serving planner selects explicit order before execution.",
            "scope":"Two distinct operations, one application per operation; ignores topological reorderings inside a pathway.",
            "checkpoint_hashes":before,"checkpoints_unchanged":before == after,"rows":rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(RamAdmissions(args.store))
    with args.output.open("x", encoding="utf-8") as out:
        print(json.dumps(result, indent=2), file=out)
    for row in result["rows"]:
        print(f"fee USD {row['inputs']['flat_fee']}: {row['matching_observation']}/2 compatible orders agree")
