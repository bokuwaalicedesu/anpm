"""Apply the original purchase endpoints and audit every numerical literal and container unit."""
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
COHORTS = ("reserve", "unseen", "fresh", "historical")
PREVIOUS = HERE.parents[1] / "2026-12-13-purchase-roles" / "evaluation"
spec = spec_from_file_location("original_price_grader", PREVIOUS / "grade.py")
original = module_from_spec(spec)
spec.loader.exec_module(original)
original.HERE = HERE
# The older grader treated every -ies plural as -y. For "pies" this yields "py".
# The adjudication changes only the literal pie/pies reference in the grader.
_original_noun = original.noun
def noun(value):
    return _original_noun(re.sub(r"\bpies\b", "pie", str(value), flags=re.IGNORECASE))

original.noun = noun
money = original.money
expected_ports = original.expected_ports
COUNTS = "zero one two three four five six seven eight nine ten".split()


def dollars(literal):
    # Read the original source token(s), independently of the serving normalizer.
    number = re.fullmatch(r"\$\s*(\d+(?:\.\d{1,2})?)", literal)
    if number:
        return Decimal(number[1])
    cents = re.fullmatch(r"(\d+)\s*(?:cents?|¢)", literal, re.IGNORECASE)
    return Decimal(cents[1]) / 100 if cents else None


def verify_operands(question, row, evidence):
    actual = row["observed_ports"]
    for key, span in actual["ports"].items():
        text = span["text"].lower()
        if key in ("known_quantity", "unknown_quantity"):
            value = COUNTS.index(text) if text in COUNTS else int(text) if text.isdigit() else None
        else:
            value = dollars(text)
        if value != Decimal(str(span["value"])):
            return f"The original text of {key} does not support its numerical value."

    # Split pricing such as "paint was $9 a tin" must bind both the contents and unit.
    known = actual["items"]["known"]
    product = row["expected_ports"]["known_item"]
    head, sep, contents = product.partition(" of ")
    owner = original.noun(known["unit_price"]["text"])
    unit_required = bool(sep and original.noun(contents) == owner)
    binding = next(d for d in original.dictionaries(evidence["stages"]) if d.get("ports") == actual["ports"])
    unit = binding.get("price_unit")
    if unit_required and not unit:
        return "The price names the contents but the quoted unit is absent."
    if unit:
        actual["price_unit"] = unit
        left, right = unit.get("start"), unit.get("end")
        if not (isinstance(left, int) and isinstance(right, int)
                and 0 <= left < right <= len(question)
                and question[left:right] == unit["text"]
                and original.noun(head) == original.noun(unit["text"])):
            return "The separately quoted price unit does not match the counted item."
    actual["original_numbers_verified"] = True
    return ""


def score(cohort, arm):
    directory = HERE / cohort
    if cohort == "unseen":
        for case in json.loads((directory / "panel.json").read_bytes()):
            if "clarification_terms" in case:
                original.CLARIFICATION_ANCHORS[case["id"]] = case["clarification_terms"]
    grades = original.score(cohort, arm)
    recorded = json.loads((directory / (arm + ".json")).read_bytes())["rows"]
    for grade, evidence in zip(grades, recorded, strict=True):
        if grade["role_grade"] == "Verified":
            failure = verify_operands(evidence["case"]["prompt"], grade, evidence)
            if failure:
                grade["role_grade"] = "Wrong role or value"
                grade["observed_ports"]["verification_error"] = failure
                if grade["correct"]:
                    grade["grade"] = "Correct amount, role mismatch"
        grade["confirmed"] = grade["eligible"] and grade["correct"] and grade["role_grade"] == "Verified"
    return grades


if __name__ == "__main__":
    arm = sys.argv[1]
    for cohort in COHORTS:
        if not (HERE / cohort / f"{arm}.json").exists():
            continue
        grades = score(cohort, arm)
        (HERE / cohort / f"{arm}.grades.json").write_text(json.dumps(grades, ensure_ascii=False, indent=2) + "\n")
        print(cohort, [(g["id"], g["grade"]) for g in grades if g["eligible"]],
              "protected", sum(g["correct"] for g in grades if not g["eligible"]))
