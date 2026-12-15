"""Tests for argument scope, independently checked admissions and numerical transfer."""
from fractions import Fraction
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_client
import moc_percentage as pct

LOST = "A tank held 200 litres and lost 10 percent. How much was lost?"
REMAIN = "A tank held 200 litres and lost 10 percent. How much remained?"
GAIN = "A tank held 200 litres and increased by 10 percent. What is the new volume?"


def teacher(text):
    return {"id": "ordinary-proof", "route": "inkling", "answer": text, "prompt_rows": 50,
            "decode_rows": 18, "finish_reason": "eos", "engine_timings": {}}


class PercentageTests(unittest.TestCase):
    def test_quantity_selection_and_public_teacher_proofs(self):
        for prompt, op, value, reply in (
            (LOST, "amount_lost", 20, "20 litres\n200 * 0.10 = 20 litres"),
            (REMAIN, "remaining", 180, "180 litres\n200 * (1 - 0.10) = 180 litres"),
            (GAIN, "increased_final", 220, "220 litres\n200 + 200 * 0.10 = 220 litres")):
            with self.subTest(op=op):
                b = pct.bind(prompt)
                self.assertEqual(b["operation"], op)
                program = pct.compose(b)
                self.assertEqual(pct.execute(program, b)[1], value)
                self.assertEqual(len(pct.validate(program, b, teacher(reply), None)["changed_inputs"]), 4)
                self.assertTrue({"rate", "base", "unit"}.isdisjoint(pct.contract(b)))

    def test_changed_wording_values_unit_and_exact_decimals(self):
        for text, result in (
                ("A tank held 125 litres and then lost 38 percent. Give the remaining volume and justify your arithmetic.", "77.5"),
                ("After a 12.5% reduction from 37.5 kg, what remains?", "32.8125"),
                ("How many litres were lost after a 2% loss from 25 liters?", "0.5"),
                ("A library had 150 books. 20% were lost. What remains?", "120")):
            with self.subTest(text=text):
                b = pct.bind(text)
                self.assertIsNotNone(b)
                self.assertEqual(pct.execute(pct.compose(b), b)[1], Fraction(result))

    def test_missing_conflicting_or_unsupported_arguments(self):
        for prompt in (
                "A tank held some litres and lost 10%. How much remained?",
                "A tank held 200 litres and lost 10. How much remained?",
                "A tank held 200 litres and lost 10%. How many kilograms remain?",
                "A tank held 200 litres and lost 10%. What is the remaining price?",
                "A tank held 200 litres and increased by 10%. How much was lost?",
                "A tank held 60 litres and lost 110%. What remains?",
                "A batch had 3 people and lost 50%. How much remained?",
                "A tank held 10 litres and lost 10% then 2%. How much remained?",
                REMAIN + " Translate the answer into German.", "Translate: " + LOST,
                "A tank held 50 litres and lost 15%. What is the percentage change?"):
            with self.subTest(text=prompt):
                self.assertIsNone(pct.bind(prompt))

    def test_evidence_rejects_wrong_quantity_unit_and_invalid_math(self):
        b = pct.bind(REMAIN)
        for answer in ("180 litres", "20 litres\n200 * 0.1 = 20", "180 litres\n200 * 0.9 = 180 kg",
                       "180 litres\n200 + 20 = 180", "180 litres\n90 + 90 = 180",
                       "180 litres\n1 / 0 = 180", "180 litres\n200 * 0.9 = 180\nOr 20 litres."):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                pct.validate(pct.compose(b), b, teacher(answer), None)
        with self.assertRaises(ValueError):
            pct.execute(pct.compose(pct.bind(LOST)), b)

    def test_first_encounter_persists_only_validated_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "isolated.sqlite"
            def request(prompt):
                return moc_client.ask_moc(prompt, admissions_path=db, save=False)
            with patch.object(moc_client, "native_control", return_value=teacher("180 litres\n200 * 0.9 = 180")) as model:
                cold = request(REMAIN)
                hot = request("A tank held 125 litres and then lost 38 percent. Give the remaining volume and justify your arithmetic.")
                different = request(LOST)
                missing = request("A tank lost 50%. What remains?")
                self.assertEqual(model.call_count, 3)
            self.assertEqual((cold["route"], cold["admission"]["decision"]), ("inkling", "admitted"))
            self.assertEqual((hot["skill"], hot["route"], hot["prompt_rows"], hot["decode_rows"]),
                             ("percentage_change", "moc", 0, 0))
            self.assertTrue(hot["answer"].startswith("77.5 litres"))
            self.assertEqual(hot["program"], cold["candidate_program"])
            self.assertEqual(different["admission"]["decision"], "rejected")
            self.assertEqual(missing["admission"]["decision"], "unrecognized")
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("select count(*) from procedures").fetchone(), (1,))
