"""Checks for paired study scoring, including arithmetically coincidental answers."""
from pathlib import Path
import runpy
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
STUDY = runpy.run_path(str(ROOT / "scripts/bench-percentage-binding.py"))
BASELINE = STUDY["model"](STUDY["OLD"], STUDY["OLD_SHA"], "prior_percentage_test")


class BindingScoringTests(unittest.TestCase):
    def test_right_number_from_wrong_inputs_or_operation_is_a_failure(self):
        request = "A tank held 90 litres and lost 50 percent. What remains?"
        # Both amount lost and amount remaining are 45; a numerical-only oracle would miss the error.
        expected = {"operation":"amount_lost", "base":"90", "rate":"50", "unit":"litres"}
        result = STUDY["decision"](BASELINE, request, expected)
        self.assertTrue(result["value_correct"])
        self.assertFalse(result["exact"])
        self.assertFalse(result["slots_correct"])

    def test_false_accept_and_correct_abstention_are_distinct(self):
        self.assertEqual(STUDY["decision"](BASELINE, "A tank held 90 litres and lost 50 percent. What remains?", None)["outcome"],
                         "Incorrect acceptance")
        self.assertTrue(STUDY["decision"](BASELINE, "Write a limerick.", None)["exact"])
