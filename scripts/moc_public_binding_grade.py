"""Score the sealed public-binding transfer panel without reading training examples or calling a model."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re


PANEL = Path(__file__).resolve().parents[1] / "benchmarks/public-binding/holdout-v1.json"
PANEL_SHA256 = "b43178081d1da71f20f27df2799ddad378005b76891cbe4becbfdefa9c9bff64"
NUMBER = r"-?(?:0|[1-9]\d*)(?:\.\d+)?"
# Evaluate the answer visible to the caller. Extra equations may follow its first sentence.
QUANTITY = re.compile(rf"({NUMBER})\s+([A-Za-z]+)(?=\.(?:\s|$)|\n|$)")
CURRENCY = re.compile(rf"(\$|USD\s+|EUR\s+|€)({NUMBER})(?=\.(?:\s|$)|\n|$)")


def load_panel():
    payload = PANEL.read_bytes()
    if sha256(payload).hexdigest() != PANEL_SHA256:
        raise ValueError("Sealed evaluation panel changed")
    cases = json.loads(payload)["cases"]
    ids = [case["id"] for case in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate evaluation ID")
    for case in cases:
        expected = case["expected"]
        if expected is not None:
            base, rate = Fraction(expected["base"]), Fraction(expected["rate"])
            delta = base * rate / 100
            correct = {"remaining": base - delta, "amount_lost": delta,
                       "increased_final": base + delta}[expected["operation"]]
            if Fraction(expected["amount"]) != correct:
                raise ValueError("Reference arithmetic mismatch for " + case["id"])
    return cases


def parse_display(answer):
    """Return a quantity and canonical unit from the ANPM renderer's visible answer."""
    if not isinstance(answer, str):
        return None
    text = answer.strip()
    if match := QUANTITY.match(text):
        value, unit = match.groups()
        return Fraction(value), {"usd": "dollars", "eur": "euros"}.get(unit.lower(), unit.lower())
    if match := CURRENCY.match(text):
        symbol, value = match.groups()
        return Fraction(value), "dollars" if symbol.strip() in {"$", "USD"} else "euros"
    return None


def grade(case, *, served, binding, answer, teacher_positions=0):
    """Score one ANPM routing decision. A decline can be graded without running the fallback."""
    if type(served) is not bool or type(teacher_positions) is not int or teacher_positions < 0:
        raise ValueError("Expected a Boolean route and nonnegative integer teacher position count")
    if served and teacher_positions:
        raise ValueError("An ANPM-only answer cannot include teacher positions")
    expected = case["expected"]
    checks = {}
    if served and expected is not None:
        actual = binding if isinstance(binding, dict) else {}
        for key in ("base", "rate"):
            try:
                checks[key] = Fraction(str(actual.get(key))) == Fraction(expected[key])
            except (ValueError, ZeroDivisionError):
                checks[key] = False
        for key in ("unit", "operation"):
            checks[key] = actual.get(key) == expected[key]
        checks["visible_value_and_unit"] = parse_display(answer) == (Fraction(expected["amount"]), expected["unit"])
    if served:
        outcome = "correct_serve" if checks and all(checks.values()) else "wrong_accept"
    else:
        outcome = "correct_deferral" if expected is None else "missed_supported"
    return {"id": case["id"], "family": case["family"], "supported": expected is not None,
            "served": served, "outcome": outcome, "checks": checks}


def summarize(grades, training_positions):
    """Report yield per actual Inkling position. A zero-cost baseline has no ratio."""
    rows = list(grades)
    if type(training_positions) is not int or training_positions < 0:
        raise ValueError("Expected a nonnegative integer training cost")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate evaluation IDs in aggregate")
    counts = Counter(row["outcome"] for row in rows)
    supported = sum(row["supported"] for row in rows)
    total_served = sum(row["served"] for row in rows)
    return {"cases": len(rows), "supported_cases": supported, "guard_cases": len(rows) - supported,
            "correct_serves": counts["correct_serve"], "wrong_acceptances": counts["wrong_accept"],
            "wrong_acceptances_on_guards": sum(row["served"] and not row["supported"] for row in rows),
            "correct_deferrals": counts["correct_deferral"], "missed_supported": counts["missed_supported"],
            "total_served": total_served,
            "wrong_accept_fraction_among_served": counts["wrong_accept"] / total_served if total_served else None,
            "training_positions": training_positions,
            "correct_serves_per_1000_training_positions":
                1000 * counts["correct_serve"] / training_positions if training_positions else None}
