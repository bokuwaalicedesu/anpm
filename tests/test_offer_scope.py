import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_offer_scope import ScopeModel, qualify, scene

BASE = "A thermos costs $75. The shop offers a 20% discount on the thermos."
ASK = " How much will I pay for the thermos?"


def observation(text, label, price, actual_offer="thermos", **overrides):
    rec = dict(priced_item="thermos", offer_item=actual_offer, applies=label, price=price or "unknown")
    run = dict(
        id=text,
        route="inkling",
        finish_reason="eos",
        prompt_rows=30,
        prompt=text,
        answer=json.dumps({**rec, **overrides}),
    )
    return qualify(text, run, label, price)


def receipts():
    cases = [
        ("", "yes", "60"),
        (" The thermos is included in the offer.", "yes", "60"),
        (" The thermos is excluded from the offer.", "no", "75"),
        (" A voucher is required.", "unknown", None),
        (" A voucher is required. I have the voucher.", "yes", "60"),
        (" A voucher is required. I don't have the voucher.", "no", "75"),
    ]
    output = [observation(BASE + clause + ASK, label, value) for clause, label, value in cases]
    output.append(observation(BASE.replace("on the thermos", "on the toaster") + ASK, "no", "75", "toaster"))
    return output


class OfferScopeTest(unittest.TestCase):
    def test_counterfactual_discrimination_and_zero_shot_floor(self):
        model = ScopeModel()
        self.assertFalse(model.predict(BASE + ASK)["serve"])
        with self.assertRaises(ValueError):
            model.learn_family(receipts()[:1])
        self.assertEqual(model.learn_family(receipts()), 7)
        self.assertFalse(model.predict(BASE.replace("on the thermos", "on the toaster") + ASK)["serve"])
        self.assertEqual(model.predict(BASE + " A voucher is required." + ASK)["applies"], "unknown")
        self.assertTrue(model.predict(BASE + " A voucher is required. I have the voucher." + ASK)["serve"])
        self.assertFalse(model.predict(BASE + " The thermos is excluded from this offer." + ASK)["serve"])

    def test_fresh_product_price_and_trace_without_item_dictionary(self):
        model = ScopeModel()
        model.learn_family(receipts())
        prompt = (
            "A compact sander is priced at 48 dollars. A 12.5% discount applies to the compact sander. "
            "What is the sale price of the compact sander?"
        )
        result = model.predict(prompt)
        self.assertTrue(result["serve"])
        self.assertEqual(
            result["bindings"], dict(base="48", rate="12.5", unit="dollars", operation="remaining")
        )
        self.assertIn(
            dict(source="discount_rate", relation="advertised_for", target="compact sander"),
            result["relations"],
        )
        self.assertFalse(
            model.predict(prompt.replace("applies to the compact sander", "applies to a heavy sander"))[
                "serve"
            ]
        )

    def test_native_answer_grounding(self):
        for replace in [
            dict(priced_item="spoon"),
            dict(offer_item="mug"),
            dict(applies="no"),
            dict(price="75"),
        ]:
            with self.assertRaises(ValueError):
                self._invalid(replace)
        with self.assertRaises(ValueError):
            qualify(
                BASE + ASK, dict(route="inkling", id="raw", prompt_rows=3, finish_reason="limit"), "yes", 60
            )

    def _invalid(self, overrides):
        rec = dict(priced_item="thermos", offer_item="thermos", applies="yes", price="60")
        native = dict(
            route="inkling",
            id="proof",
            prompt_rows=30,
            finish_reason="eos",
            answer=json.dumps({**rec, **overrides}),
        )
        return qualify(BASE + ASK, native, "yes", 60)

    def test_price_query_and_conditions_are_consumed_in_full(self):
        model = ScopeModel()
        model.learn_family(receipts())
        for prompt in [
            BASE,
            BASE + " What is the original price?",
            BASE + ASK[:-1] + " and the savings?",
            BASE + " It is only valid on Tuesdays." + ASK,
            BASE + " A voucher is required. My sister has a voucher." + ASK,
            BASE + " A coupon is required. I have a voucher." + ASK,
            BASE + " A voucher is required. I have the voucher. I lack a voucher." + ASK,
            BASE.replace("The shop offers a 20% discount on the thermos", "20% of the thermoses are red")
            + ASK,
            BASE + " The base price includes the discount already." + ASK,
            "A red hat costs $75. A 20% discount applies to blue hats. How much do I pay for the red hat?",
        ]:
            self.assertFalse(model.predict(prompt)["serve"], prompt)

    def test_portable_merging_and_crc(self):
        model = ScopeModel()
        model.learn_family(receipts())
        with TemporaryDirectory() as directory:
            path = Path(directory) / "scope.bin"
            model.dump(path)
            ScopeModel().dump(path)
            self.assertEqual(ScopeModel.load(path).rules, model.rules)
            self.assertEqual(len(path.read_bytes()), 11 + 34 * 7)
            path.write_bytes(path.read_bytes()[:-1])
            with self.assertRaises(ValueError):
                ScopeModel.load(path)


if __name__ == "__main__":
    unittest.main()
