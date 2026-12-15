"""Regression for false individual and aggregate readings in the semantic lane."""

import unittest

from moc_purchase_relation_teacher import VERSION
from moc_purchase_roles import Reader
from test_purchase_roles import fixture


class PurchaseSemantics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model = fixture().model
        model["sentences"] += [
            ["inventory", False, ["@Q0", "@I0C", "at", "$", "@P", "each"]],
            ["seller", False, ["@C", "cost", "$", "@P", "each"]],
            ["buyer", True, ["what", "did", "one", "@D", "cost"]],
        ]
        model["semantics"] = {
            "version": VERSION,
            "evidence": "e" * 64,
            "context_evidence": "f" * 64,
            "lexicon": [
                ["cost", "PRICE"],
                ["one", "UNIT"],
                ["each", "UNIT"],
                ["purchase", "ACQUIRE"],
                ["total", "TOTAL"],
                ["what", "GOAL"],
            ],
        }
        cls.reader = Reader(model)

    def test_local_selector_inside_a_basket(self):
        text = "3 bells at $4 each and 5 cups cost $27. What did one cup cost?"
        cents, proof = self.reader.read(text)
        self.assertEqual(cents, 300)
        self.assertTrue(proof["semantic_relations"])
        owner = proof["items"]["known"]["unit_price"]
        self.assertEqual(text[owner["start"] : owner["end"]], "bells")
        self.assertIsNone(self.reader.read(text.replace("each", "per purchase")))
        self.assertIsNone(self.reader.read(text.replace("and", "or")))

    def test_one_modifies_purchase_instead_of_goods(self):
        head = "Three bells and 5 cups cost $27."
        goal = "What did one cup cost?"
        self.assertEqual(self.reader.read(f"{head} Bells cost $4 each. {goal}")[0], 300)
        self.assertIsNone(
            self.reader.read(f"{head} Bells cost $4 in one purchase. {goal}")
        )
        self.assertIsNone(self.reader.read(f"{head} Bells cost $4 each? {goal}"))
        self.assertIsNone(
            self.reader.read(f"{head} Bells cost $4 each. What did all cups cost?")
        )
