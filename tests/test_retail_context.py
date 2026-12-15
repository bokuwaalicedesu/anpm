from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_retail_context import RetailContextModel, known_disjoint
from moc_offer_scope import ScopeModel

STUDY = ROOT / "docs/experiments/2026-12-07-context-composition/retail"
CHECKPOINT = STUDY / "retail.bin"
PRIOR = ROOT / "docs/experiments/2026-12-07-offer-scope/scope.bin"


def ask(sale, after=""):
    return f"A lamp costs $36. {sale}. {after}What is the price of the lamp?"


class RetailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new = RetailContextModel.load(CHECKPOINT)

    def test_all_and_exception_both_word_orders(self):
        for s in (
            "Everything gets a 25% discount except for the spoon",
            "All items other than the spoon are 25% off",
            "The promotion takes 25% off everything in the store apart from the spoon",
        ):
            with self.subTest(s=s):
                r = self.new.predict(ask(s))
                self.assertTrue(r["serve"], r["reason"])
                self.assertEqual(r["signature"], ["all", "other", "none"])
                self.assertEqual(r["bindings"]["base"], "36")
                self.assertFalse(self.new.predict(ask(s.replace("spoon", "lamp")))["serve"])

    def test_disjointness_is_explicit_and_fails_closed(self):
        for ex in ("lighting", "lantern", "desk lamp", "glassware", "table lamp"):
            self.assertFalse(self.new.predict(ask(f"Everything is 25% off except the {ex}"))["serve"])
        self.assertFalse(known_disjoint("notebook", "notebook computer"))

    def test_conditions_propagate_to_percentage_graph(self):
        sale = "All items other than the spoon are 25% off"
        for condition, expected in [
            ("A voucher is required. ", False),
            ("A voucher is required. I have a voucher. ", True),
            ("A voucher is required. My friend has a voucher. ", False),
            ("A voucher is required. I have a coupon. ", False),
            ("A voucher is required. I have no voucher. ", False),
            ("A valid voucher is required. I have a voucher. ", False),
        ]:
            with self.subTest(condition=condition):
                self.assertEqual(self.new.predict(ask(sale, condition))["serve"], expected)

    def test_coupon_as_mechanism_requires_holder(self):
        self.assertFalse(self.new.predict(ask("The coupon gives 25% off the lamp"))["serve"])
        self.assertTrue(
            self.new.predict(ask("The coupon gives 25% off the lamp", "I have a coupon. "))["serve"]
        )

    def test_entire_assertion_unknown_scope_and_contradictions(self):
        for s in (
            "Some merchandise is 25% off",
            "The 25% discount excludes the spoon",
            "Everything is 25% off as long as I also buy a broom",
            "The 25% discount includes the lamp. The lamp is excluded",
            "The 25% discount covers only the spoon. It includes the lamp",
            "Everything is 25%",
            "Only some items are 25% off except the spoon",
            "The 25% discount covers the spoon. It is elligible",
        ):
            self.assertFalse(self.new.predict(ask(s))["serve"], s)

    def test_list_and_new_route_trace(self):
        r = self.new.predict(
            ask("The 25% promotion includes the mug and the lamp", "The spoon is excluded. ")
        )
        self.assertTrue(r["serve"], r["reason"])
        self.assertIn(("discount_rate", "includes", "mug"), {tuple(a.values()) for a in r["relations"]})
        self.assertIn("retail.credential", {e["context"] for e in r["trace"]})

    def test_empty_and_prior_only(self):
        direct = ask("The 25% discount includes the lamp")
        self.assertFalse(RetailContextModel().predict(direct)["serve"])
        prior = RetailContextModel(ScopeModel.load(PRIOR))
        self.assertTrue(prior.predict(direct)["serve"])
        self.assertFalse(prior.predict(ask("Everything is 25% off"))["serve"])

    def test_training_requires_raw_grounded_matched_teacher_evidence(self):
        compile = run_path(str(ROOT / "scripts/compile-retail-context.py"))
        train = json.loads(compile["TRAIN"].read_bytes())["examples"]
        model, report = compile["build"](train, STUDY, PRIOR)
        self.assertEqual(model.pack(), CHECKPOINT.read_bytes())
        self.assertEqual(report["qualified"], 12)
        self.assertEqual(report["training_positions"], 10152)
        model1, _ = compile["build"](train[:7], STUDY, PRIOR)
        self.assertFalse(model1.rules)

    def test_checkpoint_integrity_concurrent_union_and_roundtrip(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / "state.bin"
            self.new.dump(target)
            RetailContextModel().dump(target)
            self.assertEqual(target.read_bytes(), CHECKPOINT.read_bytes())
            damaged = bytearray(target.read_bytes())
            damaged[-10] ^= 255
            target.write_bytes(damaged)
            with self.assertRaises(ValueError):
                RetailContextModel.load(target)

    def test_old_parser_evidence_remains_bit_identical(self):
        self.assertEqual(
            sha256(self.new.inherited.pack()).hexdigest(), sha256(PRIOR.read_bytes()).hexdigest()
        )
