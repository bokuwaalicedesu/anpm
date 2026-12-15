"""Independent evaluation of the specialized retail graph and its positive/guard contrasts."""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re

from moc_public_binding_grade import grade, summarize as summarize_bindings


PANEL = Path(__file__).resolve().parents[1] / "benchmarks/context-roots/retail-holdout-v1.json"
PANEL_SHA256 = "524be7e4cfdce6e8e363b2d630fe55b5922a3be7f3e4ef19af4f365af9cbdebc"


def load_panel():
    raw = PANEL.read_bytes()
    if sha256(raw).hexdigest() != PANEL_SHA256:
        raise ValueError("Sealed retail evaluation changed")
    rows = json.loads(raw)["cases"]
    seen_inputs = defaultdict(set)
    for case in rows:
        values = [Fraction(n) for n in re.findall(r"\d+(?:\.\d+)?", case["prompt"])]
        if len(values) != 2:
            raise ValueError(f"{case['id']} requires exactly two explicit numbers")
        seen_inputs[case["family"]].add(tuple(sorted(values)))
        expected = case["expected"]
        if expected:
            base, rate = Fraction(expected["base"]), Fraction(expected["rate"])
            if (sorted((base, rate)) != sorted(values) or expected["unit"] != "dollars"
                    or expected["operation"] != "remaining"
                    or base * (100 - rate) / 100 != Fraction(expected["amount"])):
                raise ValueError(f"{case['id']} has inconsistent ground truth")
        if (expected is not None) != (case["reference"]["decision"] == "serve"):
            raise ValueError(f"{case['id']} has inconsistent route")
    if (len(rows) != len({r["id"] for r in rows}) or
            any(len(values) != 1 for values in seen_inputs.values())):
        raise ValueError("Duplicate ID or multiple operand pairs within a contrast family")
    return rows


def summarize(cases, grades, training_positions=0):
    """Score only complete panels; measure paired decisions within fixed-input families."""
    results = list(grades)
    counts = summarize_bindings(results, training_positions)
    by_id = {r["id"]: r for r in results}
    if set(by_id) != {c["id"] for c in cases} or len(cases) != len(by_id):
        raise ValueError("Missing, duplicate or unexpected evaluation row")
    groups = defaultdict(list)
    for c in cases:
        g = by_id[c["id"]]
        if g["family"] != c["family"] or g["supported"] != (c["expected"] is not None):
            raise ValueError(f"Mislabelled grade {c['id']}")
        groups[c["family"]].append(g)
    complete = correct_pairs = pairs = 0
    for rows in groups.values():
        pos = [r for r in rows if r["supported"]]
        neg = [r for r in rows if not r["supported"]]
        if not pos or not neg:
            raise ValueError("Every contrast requires both a supported and a guard row")
        good_pos = sum(r["outcome"] == "correct_serve" for r in pos)
        good_neg = sum(r["outcome"] == "correct_deferral" for r in neg)
        correct_pairs += good_pos * good_neg
        pairs += len(pos) * len(neg)
        complete += int(good_pos + good_neg == len(rows))
    return dict(**counts, families=len(groups), complete_families=complete,
                correct_contrasts=correct_pairs, contrast_pairs=pairs)
