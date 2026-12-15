"""The explicit percent-of form must share the teacher graph and respect its units."""
from pathlib import Path
import sys
import unittest
from fractions import Fraction
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from moc_percentage import bind, contract, checked_teacher
from moc_teacher_graph import compile_teacher, execute


class PercentageOfTest(unittest.TestCase):
    def test_bind_output_separately_from_event_wording(self):
        direct = bind("what is 10%  of 200")
        self.assertEqual((direct["base"], direct["rate"], direct["unit"]), ("200", "10", ""))
        self.assertEqual(direct["requested_result"], "percentage_amount")
        lost = bind("A tank held 200 litres and lost 10%. How much was lost?")
        self.assertEqual(contract(direct), contract(lost))

    def test_missing_values_composition_and_fractional_item_counts_abstain(self):
        for request in ("What is 10% of?", "What is 10% of 20 or 40?", "What is 10% of 30 tomorrow?",
                        "What is 10% of 200 minus 3?", "Compute 7.5% of 10 people"):
            with self.subTest(request=request):
                self.assertIsNone(bind(request))

    def test_generalize_from_visible_equation_and_reject_wrong_units_or_coincidences(self):
        request = bind("what is 10% of 200")
        teacher = {"route": "inkling", "finish_reason": "eos", "id": "unit-test", "prompt_rows": 1}
        answer = "20\n10/100 * 200 = 20"
        checked_teacher(answer, request)
        graph, receipt = compile_teacher(dict(teacher, answer=answer), request)
        self.assertEqual(receipt["teacher_equation"], "10/100 * 200 = 20")
        for prompt, expected in (("What is 12.5 per cent of 64?", 8), ("find 125% of 40", 50),
                                 ("calculate 7.5% of 240 litres", 18), ("0% of 85", 0),
                                 ("0.0001% of 0.0001", Fraction(1, 10**10))):
            with self.subTest(prompt=prompt):
                result, value = execute(graph, bind(prompt))
                self.assertEqual(value, expected)
                self.assertFalse(result.startswith("18 ."))
        for bad in ("20 apples\n10/100 * 200 = 20", "20 litres\n10/100 * 200 = 20",
                    "20\n10/100 * 200 = 20 metres", "20\n10+10 = 20"):
            with self.subTest(answer=bad), self.assertRaises(ValueError):
                compile_teacher(dict(teacher, answer=bad), request)
        with self.assertRaises(ValueError):
            compile_teacher(dict(teacher, answer=answer), bind("10% of 200 litres"))
