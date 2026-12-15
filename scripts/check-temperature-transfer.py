"""Check numerical transfer and full-request scope on the desktop's normal request path."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import tempfile

from moc_client import ask_moc

# Inputs and expected routes fixed before running the live skill.
TEMPLATE = "The dial reads {n} Celsius. Give the Fahrenheit equivalent and explain how you converted it."
CASES = [
    ("first encounter", TEMPLATE.format(n="175"), "inkling", "175"),
    ("negative input, new phrasing", "Convert -12.5 Celsius to Fahrenheit and show your work.", "moc", "-12.5"),
    ("fractional input", TEMPLATE.format(n="40.5"), "moc", "40.5"),
    ("ambiguous reading", TEMPLATE.format(n="10 Celsius or 30"), "inkling", None),
    ("extra work", TEMPLATE.format(n="25") + " Then compute the price of eight tickets.", "inkling", None),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh file path for the new run")
    rows = []
    with tempfile.TemporaryDirectory(prefix="anpm-transfer-") as temp:
        store = Path(temp) / "admissions.sqlite3"
        for name, prompt, expected_route, value in CASES:
            run = ask_moc(prompt, admissions_path=store, save=False)
            expected = Fraction(value) * 9 / 5 + 32 if value is not None else None
            # The assertion below checks that an answer visibly associates the new result with Fahrenheit.
            visible = re.sub(r"[*_{}\\]", "", run.get("answer") or "")
            match = None
            if expected is not None:
                matches = re.findall(r"(?<![\w.+-])([+-]?\d+(?:\.\d+)?)\s*(?:°\s*)?(?:degrees\s*)?F(?:ahrenheit)?\b", visible, re.I)
                match = any(Fraction(n) == expected for n in matches)
            positions = [run.get("prompt_rows"), run.get("decode_rows")]
            counters_ok = positions == [0, 0] if expected_route == "moc" else (positions[0] or 0) > 0
            passed = (run["route"] == expected_route and counters_ok and match is not False)
            rows.append({"case": name, "expected_route": expected_route, "expected_fahrenheit": str(expected) if expected is not None else None,
                         "output_unit_check": match, "passed": passed, "run": run})
            print(name, run["route"], run.get("admission", {}).get("decision"), positions, passed, flush=True)
    record = {"method": "One fresh store. Learn at 175 C, then change values, then add ambiguity or scope. "
                         "Check returned route and evaluated positions on every case. Numeric cases also check the visible Fahrenheit value. "
                         "Fallback answers to the last two prompts are ungraded.", "cases": rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    if not all(row["passed"] for row in rows):
        raise SystemExit("One or more transfer checks failed; see the saved evidence.")


if __name__ == "__main__":
    main()
