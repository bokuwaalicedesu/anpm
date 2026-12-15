"""Counterfactual transfer for the receipt reader must keep source provenance."""
import unittest
from unittest.mock import patch

from moc_purchase_curriculum import CHANGED, _change, _example, _ground, training_rows


class PurchaseCurriculumTests(unittest.TestCase):
    def test_named_port_offsets_survive_reversed_inventory_order(self):
        source = "I bought 2 cups and 4 plates for $44. Plates cost $5 each. What did one cup cost?"
        with patch("moc_purchase_curriculum.teacher_configuration",return_value={"model":"test"}):
            row = _ground(("teacher-id", "plate", "cup", source), 9)
        self.assertFalse(row["qualified"])
        self.assertEqual(row["items"]["unknown"]["quantity"]["text"], "cups")
        self.assertEqual(row["items"]["known"]["unit_price"]["text"], "Plates")
        self.assertEqual(_change(row, CHANGED), "I bought 3 cups and 6 plates for $81. Plates cost $4 each. What did one cup cost?")
        self.assertIn("2 vases and 4 bowls", _example(row, "bowl", "vase"))

    def test_incomplete_or_multiple_goals_have_no_source_alignment(self):
        for source in (
            "I bought 2 cups and 4 plates for $44. A set was $5. What did one cup cost?",
            "I bought 2 cups and 4 plates for $44. Plates cost $5 each. What did one cup cost? What did they weigh?",
            "I paid $44 for 2 cups and 4 plates. Plates cost $5 each. What is the difference?",
        ):
            self.assertIsNone(_ground(("teacher-id","plate","cup",source), 9))

    def test_failed_observation_cannot_trigger_auxiliary_jobs(self):
        with patch("moc_purchase_curriculum.acquire", side_effect=AssertionError):
            self.assertEqual(training_rows(None,[{"qualified":False}]),[])


if __name__ == "__main__":
    unittest.main()
