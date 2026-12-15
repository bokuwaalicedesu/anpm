"""Guard the typed percentage roles, abstentions and the historical baseline."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import runpy
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_percentage as pct


class PercentageBindingTests(unittest.TestCase):
    def test_complete_bindings_for_known_development_set(self):
        data = json.loads((ROOT / "benchmarks/moc-percentage-locked-v1.json").read_text())
        operations = {"lost": "amount_lost", "remaining": "remaining", "increased": "increased_final"}
        for row in data["cases"]:
            with self.subTest(case=row["id"]):
                expected = None
                if row["operation"] in operations:
                    expected = {k: row[k] for k in ("base", "rate", "unit")}
                    expected["operation"] = operations[row["operation"]]
                self.assertEqual(pct.bind(row["prompt"]), expected)

    def test_bind_roles_across_clause_orders(self):
        for prompt, result, operation in (
            ("How many grams remain if a warehouse started with 130 grams and lost 12 percent?",
             "114.4", "remaining"),
            ("After a drop of 16 per cent from 50 kg, please find the amount removed in kilograms.",
             "8", "amount_lost"),
            ("A barrel contained 60 litres of oil. After gaining 4%, report the resulting volume.",
             "62.4", "increased_final"),
        ):
            with self.subTest(prompt=prompt):
                bound = pct.bind(prompt)
                self.assertIsNotNone(bound)
                self.assertEqual(bound["operation"], operation)
                self.assertEqual(pct.execute(pct.compose(bound), bound)[1], Fraction(result))

    def test_ambiguous_roles_unsupported_or_extra_work_falls_back(self):
        for prompt in (
            "A tank holds 80 litres after a 20% loss. What remains?",
            "A tank originally held 80 litres and never lost 20%. What remains?",
            "A barrel contains 30 litres and lost 40%. How many millilitres remain?",
            "A vat had 45 kg and lost 10%. What remains and how much was lost?",
            "A house had 10 units and lost 10%. What remains?",
            "A shop had 100 items and lost 10% of an unrelated order. What remains?",
            "A shop had 100 items and lost 10%. What remains? Also graph the trend.",
            "Translate 'A shop had 100 items and lost 10%. What remains?'",
            "How many units remain if an inventory has 30 units and loses either 5% or 10%?",
            "A library had 2 books and lost 12.5%. What remains?",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(pct.bind(prompt))

    def test_historical_comparison_preserves_only_execution_contract(self):
        path = ROOT / "benchmarks/frozen/moc_percentage_v1.py"
        original = runpy.run_path(str(path))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         "2deb65e76a7bb46d7c55445397f90fa3162a23d40bad54eb1f7b2be22134a4d2")
        self.assertEqual(pct.BANK, original["BANK"])
        self.assertNotEqual(pct.BINDER_SHA256, hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(pct.BINDER_SHA256, hashlib.sha256(Path(pct.__file__).read_bytes()).hexdigest())
