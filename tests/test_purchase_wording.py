"""Verify learned scalar slots, negative price-basis changes and closed clause composition."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from moc_purchase_wording import FOLDER, build_patterns, learned_binding, matches, signature
from moc_purchase_wording_teach import _install, _variant
from moc_ram import RamAdmissions


class WordingTests(unittest.TestCase):
    aliases = ("spool", "spools")
    examples = (
        "I need 8 spools. Each loose item is $1.70. What do I owe?",
        "Count 6 spools. Charge $2.19 for each item. Please calculate my total.",
    )

    def setUp(self):
        self.sigs = [signature(prompt, self.aliases)[1] for prompt in self.examples]
        self.library = build_patterns(self.sigs)

    def test_new_numbers_and_question_order(self):
        q, segments = signature(
            "Please calculate my total. Each loose item is $3.09. Count 5 spools!", self.aliases
        )
        self.assertEqual((q.count, q.alias, q.cents), (5, "spools", 309))
        self.assertEqual(matches(segments, self.library), "composed learned clauses")

    def test_currency_negation_and_scope_are_never_discarded(self):
        for prompt in (
            "I need 8 spools. Each spool is $1.70. What do I owe?",
            "I need 8 spools. Each loose item is $1.70 after discount. What do I owe?",
            "I need 8 spools. Each loose item is $1.70. What do I owe for shipping?",
            "I do not need 8 spools. Each loose item is $1.70. What do I owe?",
            "I need 8 spools. Each loose item is €1.70. What do I owe?",
            "I need 8 spools. Each loose item is -$1.70. What do I owe?",
            "I need 65 spools. Each loose item is $1.70. What do I owe?",
            "I need 8 spools and 3 more. Each loose item is $1.70. What do I owe?",
            "I need 8 rafters. Each loose item is $1.70. What do I owe?",
        ):
            parsed = signature(prompt, self.aliases)
            self.assertFalse(parsed and matches(parsed[1], self.library), prompt)

    def test_teacher_challenge_changes_both_numeric_slots_and_price_basis(self):
        shape, pos, neg, price = _variant(self.examples[0], self.aliases, {"item"}, 3)
        self.assertEqual(shape, self.sigs[0])
        self.assertEqual(signature(pos, self.aliases)[0].cents, 100)
        self.assertIn("3 spools", pos)
        self.assertIn("shipping container", neg)
        self.assertFalse(matches(signature(neg, self.aliases)[1], self.library))
        self.assertEqual(price, 100)

    def test_source_revision_must_retain_qualified_meaning(self):
        with tempfile.TemporaryDirectory() as name:
            store = RamAdmissions(Path(name))
            graph = {"id": "g", "output_port": "quantity", "source_id": "s", "aliases": self.aliases}
            result = dict(status="qualified", source_id="s", graph_id="g", patterns=self.library)
            _install(store, {"source": "fixture"}, result)
            saved = (store.path / FOLDER / "active.json").read_bytes()
            _install(store, {"source": "fixture"}, result)
            self.assertEqual((store.path / FOLDER / "active.json").read_bytes(), saved)
            with patch("moc_induced_teaching.active_records", return_value=[graph]):
                self.assertIsNotNone(learned_binding(store, self.examples[0]))
            with patch(
                "moc_induced_teaching.active_records", return_value=[{**graph, "source_id": "retired"}]
            ):
                self.assertIsNone(learned_binding(store, self.examples[0]))


if __name__ == "__main__":
    unittest.main()
