"""Exercise grounded scope induction with invented nouns and counterexamples."""
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from moc_part_quantity import PART_QUANTITY_CONTRACT, bind, inspect_binding
from moc_part_quantity_teaching import evaluate, qualify
from moc_ram import RamAdmissions


SOURCE = ("A bundle of fabric weighs 1200 grams. Each segment weighs 30 grams. "
          "Ida used half the bundle. How many segments did Ida use?")


def receipt(key, answer):
    return {"route":"inkling", "id":key, "teacher_adapter":"native", "finish_reason":"eos",
            "prompt_rows":43, "decode_rows":11, "answer":answer}


class QuantityScopeTests(TestCase):
    def setUp(self):
        self.store = RamAdmissions(Path(self.enterContext(TemporaryDirectory()))/"pathways")
        self.frame = inspect_binding(SOURCE)
        self.answer = receipt("ordinary", "Ida used 20 segments.")

    def teacher(self, *, container="bundle", determined=False, allow_repair=False):
        def respond(messages, *, response_schema, **kwargs):
            keys = response_schema["properties"]
            if "container" in keys:
                key = "relation"
                value = {"container":container, "contents":"fabric", "count_unit":"segments", "reference":"container"}
            elif "noun" in keys:
                key, value = "locate", {"noun":"bundle"}
            elif "whole_measure" in keys:
                changed = "different unmeasured" in messages[-1]["content"]
                key = "altered" if changed else "original"
                value = {"whole_measure": "UNKNOWN" if changed and allow_repair else "1200"}
            elif "determined" in keys:
                key = "negative"
                value = {"determined":determined}
            elif "expression" in keys:
                key = "expression"
                value = {"expression":"share*(whole/per_unit)"}
            else:
                q = inspect_binding(messages[-1]["content"])
                count = q.whole*q.share/q.per_unit
                key, value = str(count), {"arithmetic":f"{q.whole}/{q.per_unit} * {q.share} = {count}","selected_units":int(count),"unit":q.unit}
            return dict(receipt(key, str(value)), structured=value)
        return respond

    def test_requires_both_checkpoints_and_reuses_lexical_scope_offline(self):
        self.assertIsNone(bind(SOURCE, self.store))
        self.assertEqual(self.frame.source[slice(*self.frame.scope.reference_span)], "the bundle")
        qualify(self.store, SOURCE, self.frame, self.answer, teacher=self.teacher())
        reopened = RamAdmissions(self.store.path)
        changed = self.frame.changed_prompt(1800, 25, Fraction(1, 4))
        changed = changed.replace("bundle of fabric", "fabric bundle")
        frame = bind(changed, reopened)
        self.assertEqual(evaluate(reopened.lookup_execution(PART_QUANTITY_CONTRACT)["graph"], frame)[0],18)
        for old, new in (("half the bundle","half the fabric"), ("bundle of fabric","bundle of wire"),
                         ("bundle of fabric","bundles of fabric"), ("half the bundle","half the bundles"),
                         ("Each segment","Each piece"), ("Ida used","Ian used")):
            with self.subTest(new=new):
                self.assertIsNone(bind(SOURCE.replace(old,new), reopened))

    def test_failed_grounding_or_teacher_boundary_neither_promotes_nor_enables(self):
        for teacher in (self.teacher(container="tube"), self.teacher(determined=True)):
            with self.assertRaises(ValueError):
                qualify(self.store, SOURCE, self.frame, self.answer, teacher=teacher)
            self.assertIsNone(self.store.lookup_execution(PART_QUANTITY_CONTRACT))
            self.assertIsNone(self.store.lookup_execution(self.frame.scope.contract()))

    def test_repair_requires_compatible_independent_counterfactual(self):
        result = qualify(self.store, SOURCE, self.frame, self.answer,
                         teacher=self.teacher(container="capsule", allow_repair=True))
        self.assertEqual(result["scope_evidence"]["repair"]["first_proposal"]["container"], "capsule")
        self.assertIsNotNone(bind(SOURCE, self.store))
        for word in ("a", "each", "some", "their"):
            self.assertIsNone(bind(SOURCE.replace("half the bundle", "half "+word+" bundle"), self.store))
        self.assertIsNotNone(bind(SOURCE.replace("A bundle", "Their bundle").replace("half the", "half their"), self.store))

    def test_singular_share_does_not_select_aggregate_plural_contents(self):
        aggregate = SOURCE.replace("bundle of fabric", "bundle of patches").replace("half the bundle","half the patches")
        self.assertEqual(inspect_binding(aggregate).scope.reference, "contents")
        self.assertIsNone(inspect_binding(aggregate.replace("half the patches","half the patch")))
