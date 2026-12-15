"""Adversarial tests for linguistic singulars, arithmetic ones and literal source ownership."""

import unittest
from moc_induced_program import synthesize
from moc_induced_grounding import check_source


class NamingTests(unittest.TestCase):
    def verify(
        self,
        text,
        unit="three pins",
        extra="",
        factor=3,
        offset=0,
        singular="dopak",
        aliases=("dopak", "dopaks"),
    ):
        def pairs(values):
            return [(i, factor * i + offset) for i in values]

        code, _ = synthesize(pairs([1, 4, 17, 41]), pairs([2, 13, 59]), minimum=1, maximum=64)
        return check_source(
            text,
            dict(rule="uniform", per_unit_quote=unit, once_per_order_quote=extra),
            code,
            (1, 64),
            singular=singular,
            aliases=aliases,
        )

    def test_single_linguistic_one_and_operational_one_per_order(self):
        text = (
            "One packet is named a dopak, plural dopaks. Each dopak holds three pins. "
            "Every order includes one bonus pin."
        )
        r = self.verify(text, extra="one bonus pin", offset=1)
        self.assertEqual((r["per_unit"], r["once_per_order"], r["inputs_checked"]), (3, 1, 64))
        self.assertEqual(
            [(s["start"], s["end"], text[s["start"] : s["end"]]) for s in r["naming_number_spans"]],
            [(0, 3, "One")],
        )
        with self.assertRaisesRegex(ValueError, "every explicitly stated count"):
            self.verify(text)
        with self.assertRaisesRegex(ValueError, "Source audit failed"):
            self.verify(text, extra="one bonus pin", offset=0)

    def test_paired_linguistic_numbers_link_to_real_carrier_and_aliases(self):
        text = "A dopak is a sealed roll containing three pins. Staff say dopak for one roll and dopaks for more than one."
        r = self.verify(text)
        roles = r["naming_number_spans"]
        self.assertEqual([row["role"] for row in roles], ["singular_alias", "plural_alias_threshold"])
        self.assertTrue(
            all(text[row["start"] : row["end"]] == "one" and row["carrier"] == "roll" for row in roles)
        )
        for bad in (
            text.replace("one roll", "one pin"),
            text.replace("one roll", "one crate"),
            text.replace("dopaks for", "othernames for"),
            text.replace("Staff say", "Staff send"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.verify(bad)

    def test_same_sentence_operational_count_must_still_bind(self):
        text = (
            "Each dopak holds three pins. One packet is named a dopak, plural dopaks, "
            "and every order also gets one bonus pin."
        )
        self.assertEqual(self.verify(text, extra="one bonus pin", offset=1)["once_per_order"], 1)
        with self.assertRaises(ValueError):
            self.verify(text)
        with self.assertRaises(ValueError):
            self.verify(text.replace("one bonus pin", "three fewer pins"), extra="three fewer pins", offset=3)

    def test_wrong_referents_or_unsupported_conditions_still_defer(self):
        body = "Each dopak holds three pins."
        bad = [
            "One packet is named a dax, plural daxen. " + body,
            "One packet is named a dopak, plural fips. " + body,
            "One packet is named a dopak, plural dopaks. Each dax holds three pins.",
            "One buyer is named a dopak, plural dopaks. " + body,
            "One packet might be named a dopak, plural dopaks. " + body,
            "One packet is named a dopak, plural dopaks. " + body + " Send one extra in each case.",
            "One packet is named a dopak, plural dopaks. " + body + " If local, each order has one free pin.",
            "One packet is named a dopak, plural dopaks. " + body + " Subtract one per delivery.",
            "One packet is named a dopak and also costs one token. " + body,
            "Without three pins one packet is named a dopak; plural dopaks.",
            "One packet is named a dopak, plural dopaks. Each dopak holds washers and each box holds three pins.",
            "One packet is named a dopak, plural dopaks. Each dopak holds three pins per day.",
            "One packet is named a dopak, plural dopaks, and every order gets a free pin. " + body,
        ]
        for text in bad:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.verify(text)
        for singular, aliases in (
            ("other", ("other", "others")),
            ("dopak", ("dopaks",)),
            ("dopak", ("dopak", "dopax")),
        ):
            with self.subTest(singular=singular, aliases=aliases), self.assertRaises(ValueError):
                self.verify(
                    "One packet is named a dopak, plural dopaks. " + body, singular=singular, aliases=aliases
                )

    def test_units_operands_and_legacy_receipt_shape(self):
        text = "Each dopak holds three pins. Every order includes one bonus pin."
        r = self.verify(text, extra="one bonus pin", offset=1)
        self.assertNotIn("naming_number_spans", r)
        with self.assertRaises(ValueError):
            self.verify(text, unit="one bonus pin", extra="three pins", factor=1, offset=3)
        named = "One packet is called a dopak. Each dopak holds one pin."
        r = self.verify(named, unit="one pin", factor=1)
        self.assertEqual(r["per_unit"], 1)
        self.assertEqual(len(r["naming_number_spans"]), 1)


if __name__ == "__main__":
    unittest.main()
