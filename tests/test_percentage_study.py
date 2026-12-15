"""Checks on the independent visible-answer grading and coverage denominators."""
from decimal import Decimal
from pathlib import Path
import runpy
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
bench = runpy.run_path(str(ROOT / "scripts/bench-percentage.py"))


class PercentageStudyTests(unittest.TestCase):
    def test_decimal_oracle_distinguishes_requests_on_identical_inputs(self):
        data = {"base": "12.5", "rate": "20", "unit": "kg"}
        for operation, expected in (("lost", "2.5"), ("remaining", "10"), ("increased", "15")):
            self.assertEqual(bench["oracle"]({**data, "operation": operation}), Decimal(expected))

    def test_answer_check_requires_the_expected_visible_value_and_unit(self):
        case = dict(base="12.5", rate="20", unit="kg", operation="remaining")
        for answer, finished, expected in [
            ("10 kilograms\n12.5 - 2.5 = 10 kg", "eos", True), ("10 litres", "eos", False),
            ("10 kg\nFinal answer: 2.5 kg", "eos", False), ("10 kg", "limit", False)]:
            self.assertEqual(bench["grade"](case, {"answer": answer, "finish_reason": finished})["pass"], expected)


if __name__ == "__main__":
    unittest.main()
