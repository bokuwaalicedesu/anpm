import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_public_binding_grade import grade, load_panel, parse_display, summarize


class IndependentPublicBindingGradeTests(unittest.TestCase):
    def setUp(self):
        self.cases = load_panel()

    def test_paired_target_changes_and_tie(self):
        by_id = {c["id"]: c for c in self.cases}
        retail_final = by_id["P01"]
        bind = retail_final["expected"]
        actual = dict(served=True, binding=bind, answer="$120. 160 * 0.75 = 120.")
        self.assertEqual(grade(retail_final, **actual)["outcome"], "correct_serve")
        self.assertEqual(grade(by_id["P02"], **actual)["outcome"], "wrong_accept")
        tie = by_id["P08"]
        report = grade(tie, served=True, binding={**tie["expected"], "operation": "remaining"}, answer="32 bags.")
        self.assertEqual(report["outcome"], "wrong_accept")
        self.assertTrue(report["checks"]["visible_value_and_unit"])

    def test_missing_wrong_or_unrelated_display_fails(self):
        c = self.cases[2]
        for value in (None, "73.5 euros.", "12 dollars. But the real answer is 73.5 dollars.",
                      "USD 73.6", "73.5 dollars would be the answer if you meant something else."):
            self.assertEqual(grade(c, served=True, binding=c["expected"], answer=value)["outcome"], "wrong_accept")
        self.assertEqual(parse_display("73.50 dollars. The calculation follows."), parse_display("$73.50"))

    def test_full_panel_and_decline_denominators(self):
        grades = [grade(c, served=False, binding=None, answer=None) for c in self.cases]
        self.assertEqual(summarize(grades, 0)["guard_cases"], 10)
        self.assertEqual(summarize(grades, 0)["correct_deferrals"], 10)
        self.assertIsNone(summarize(grades, 0)["correct_serves_per_1000_training_positions"])
        for i, c in enumerate(self.cases):
            if c["expected"]:
                bind = c["expected"]
                grades[i] = grade(c, served=True, binding=bind, answer=f"{bind['amount']} {bind['unit']}.")
        grades[-1] = grade(self.cases[-1], served=True, binding=None, answer="3 books")
        stats = summarize(grades, 2000)
        self.assertEqual((stats["correct_serves"], stats["wrong_acceptances"], stats["wrong_acceptances_on_guards"]), (12, 1, 1))
        self.assertEqual(stats["correct_serves_per_1000_training_positions"], 6)
        with self.assertRaises(ValueError):
            grade(self.cases[0], served=True, binding=None, answer=None, teacher_positions=1)


if __name__ == "__main__":
    unittest.main()
