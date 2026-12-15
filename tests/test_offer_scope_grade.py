import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_offer_scope_grade import grade, load_panel, summarize


class FixedScopeContrastTests(unittest.TestCase):
    def test_every_matched_contrast_requires_both_decisions(self):
        cases = load_panel()
        correct = [grade(c, served=c["expected"] is not None, binding=c["expected"],
                         answer=(c["expected"] or {}).get("amount", "") + " dollars.") for c in cases]
        scored = summarize(correct, 1000)
        self.assertEqual((scored["correct_contrasts"],scored["contrast_pairs"],scored["complete_families"]),
                         (16,16,8))
        representative = next(c for c in cases if c["reference"]["rationale"] == "wrong_holder")
        false_serve = grade(representative,served=True,binding={"operation":"remaining"},answer="68 dollars.")
        revised = [false_serve if r["id"] == representative["id"] else r for r in correct]
        damaged = summarize(revised)
        self.assertEqual(damaged["wrong_acceptances_by_reference"], {"wrong_holder":1})
        self.assertLess(damaged["correct_contrasts"],damaged["contrast_pairs"])
        self.assertEqual(damaged["complete_families"],7)

    def test_a_universal_deferral_never_separates_a_contrast(self):
        cases = load_panel()
        grades = [grade(c, served=False, binding=None, answer=None) for c in cases]
        rejected = summarize(grades)
        self.assertEqual((rejected["correct_deferrals"],rejected["correct_serves"],
                          rejected["correct_contrasts"],rejected["complete_families"]),
                         (14,0,0,0))
        with self.assertRaises(ValueError):
            summarize(grades[1:])
        with self.assertRaises(ValueError):
            summarize(grades + grades[:1])
