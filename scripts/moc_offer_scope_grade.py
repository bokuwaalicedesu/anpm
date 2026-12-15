"""Independent fixed-panel decision and output checks for the sale-price scope study."""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re

from moc_public_binding_grade import grade, summarize as summarize_binding

PANEL = Path(__file__).resolve().parents[1] / "benchmarks/offer-scope/holdout-v1.json"
PANEL_SHA256 = "4c8e5ee8af7b60c3f3d4a55707a49527d9e8145ca497d7b72dc95870824dd6b5"
NUMBERS = re.compile(r"\d+(?:\.\d+)?")


def load_panel():
    raw = PANEL.read_bytes()
    if sha256(raw).hexdigest() != PANEL_SHA256:
        raise ValueError("The frozen offer-scope fixture changed")
    panel = json.loads(raw)["cases"]
    if len({case["id"] for case in panel}) != len(panel):
        raise ValueError("Duplicate offer-scope case")
    family_numbers = defaultdict(set)
    for case in panel:
        numbers = tuple(sorted(Fraction(n) for n in NUMBERS.findall(case["prompt"])))
        if len(numbers) != 2:
            raise ValueError("Expected exactly two quantities in " + case["id"])
        family_numbers[case["family"]].add(numbers)
        expected = case["expected"]
        if expected is None:
            if case["reference"]["decision"] != "defer":
                raise ValueError("Guard must require deferral")
            continue
        base, rate = Fraction(expected["base"]), Fraction(expected["rate"])
        if (tuple(sorted((base, rate))) != numbers or expected["unit"] != "dollars"
                or expected["operation"] != "remaining" or case["reference"]["decision"] != "serve"
                or base * (100-rate) / 100 != Fraction(expected["amount"])):
            raise ValueError("Unexpected amount or unit in " + case["id"])
    if any(len(items) != 1 for items in family_numbers.values()):
        raise ValueError("Numerical inputs differed within a contrast family")
    return panel


def summarize(grades, training_positions=0):
    """Joint family success requires both a correct graph answer and correct guard decisions."""
    rows = list(grades)
    basic = summarize_binding(rows, training_positions)
    by_id = {row["id"]: row for row in rows}
    cases = load_panel()
    if set(by_id) != {case["id"] for case in cases}:
        raise ValueError("Offer-scope summary requires the entire sealed panel")
    families = defaultdict(list)
    failures = Counter()
    for case in cases:
        row = by_id[case["id"]]
        if row["family"] != case["family"] or row["supported"] != (case["expected"] is not None):
            raise ValueError("Grade came from another scope or family")
        families[case["family"]].append(row)
        if row["outcome"] == "wrong_accept":
            failures[case["reference"]["rationale"]] += 1
    correct_contrasts = contrast_pairs = complete_families = 0
    for members in families.values():
        positives = [r for r in members if r["supported"]]
        negatives = [r for r in members if not r["supported"]]
        if not positives or not negatives:
            raise ValueError("Every family requires at least one treated and untreated case")
        n_pairs = len(positives) * len(negatives)
        correct = (sum(r["outcome"] == "correct_serve" for r in positives) *
                   sum(r["outcome"] == "correct_deferral" for r in negatives))
        correct_contrasts += correct
        contrast_pairs += n_pairs
        complete_families += int(correct == n_pairs)
    return {**basic, "correct_contrasts":correct_contrasts, "contrast_pairs":contrast_pairs,
            "complete_families":complete_families, "families":len(families),
            "wrong_acceptances_by_reference":dict(failures)}
