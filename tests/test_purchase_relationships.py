"""Exact occurrence, money unit and container-relation regressions for purchase teaching."""

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch
from moc_purchase_relationships import (
    currency,
    changed_amount,
    scoped_quantities,
    check_inflection,
    package_link,
)
from moc_receipt_role_teacher import quoted, sentence


class GroundedPurchaseTests(unittest.TestCase):
    def test_amount_inherits_unit_from_the_same_source_occurrence(self):
        q = "I paid 21 dollars in total. The sticker price was 45 cents per unit."
        minor = currency(quoted(q, "45"), q)
        self.assertEqual((minor["text"], minor["value"]), ("45 cents", "0.45"))
        self.assertEqual(changed_amount(minor, "1.10"), "110 cents")
        major = currency(quoted(q, "21"), q)
        self.assertEqual((major["text"], major["value"]), ("21 dollars", "21"))
        self.assertEqual(changed_amount(major, "5.20"), "5.20 dollars")
        with self.assertRaises(ValueError):
            changed_amount(minor, "0.005")

    def test_numeral_cannot_borrow_denomination_from_another_occurrence(self):
        q = "The shop quoted 8 per item and a receipt total of $45."
        with self.assertRaisesRegex(ValueError, "denomination"):
            currency(quoted(q, "8"), q)
        q = "A rate of $0.005 was charged."
        with self.assertRaisesRegex(ValueError, "denomination"):
            currency(quoted(q, "$0.005"), q)

    def test_package_requires_both_literal_contents_and_measure(self):
        def match(text):
            return package_link(text, quoted(text, "jars of sand"), sentence(text, quoted(text, "$5")))

        answer = match("We bought three jars of sand. Sand was $5 a jar.")
        self.assertEqual(answer[0]["text"], "Sand")
        self.assertEqual(answer[1]["container"]["text"], "jar")
        self.assertIsNone(match("We bought three jars of sand. Sand was $5 a sack."))
        self.assertIsNone(match("We bought three jars of sand. Seed was $5 a jar."))

    def test_same_number_requires_two_distinct_owners(self):
        obs = dict(
            prompt="I paid $30 for four lids and four bowls. Lids were $2 each. What did one bowl cost?",
            ports={"known_quantity": "four", "unknown_quantity": "four"},
            receipts=["initial"],
            quotes={},
            items={
                "known_count_item": "lids",
                "known_price_item": "Lids",
                "target_count_item": "bowls",
                "target_goal_item": "bowl",
            },
        )
        with TemporaryDirectory() as d, patch("moc_receipt_role_teacher.call") as tutor:
            tutor.side_effect = [("a", {"declaration": "four lids"}), ("b", {"declaration": "four bowls"})]
            outcome = scoped_quantities(Path(d), obs)
            self.assertEqual(
                outcome["quotes"], {"known_quantity": "four lids", "unknown_quantity": "four bowls"}
            )
            tutor.side_effect = [("a", {"declaration": "four lids"}), ("b", {"declaration": "four lids"})]
            self.assertEqual(scoped_quantities(Path(d), obs), obs)

    def test_possible_inflection_requires_both_directions(self):
        ref = dict(kind="known", source="leaves", target="leaf", relation="inflection")
        with TemporaryDirectory() as d, patch("moc_receipt_role_teacher.call") as tutor:
            tutor.side_effect = [("a", {"word": "leaf"}), ("b", {"word": "NONE"})]
            probes = check_inflection(Path(d), ref)
            self.assertEqual(len(probes), 2)
            self.assertTrue(any(p["expected"] != p["actual"] for p in probes))
