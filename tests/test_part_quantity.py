import itertools
from fractions import Fraction
import unittest

from moc_part_quantity import bind


class PartQuantityTests(unittest.TestCase):
    course = ("Each slice of cheesecake contains 350 calories.  If there are a total of "
              "2800 calories in every cheesecake, and Kiley ate 25% of the cheesecake, "
              "how many slices of cheesecake did Kiley eat?")
    facts = ("An entire spool holds 840 meters", "each segment of the spool measures 70 meters",
             "Lee used three quarters of the spool", "how many segments did Lee use?")

    def test_original_role_values_are_exact_and_grounded(self):
        f = bind(self.course)
        self.assertEqual(f.inputs, {"whole": 2800, "per_unit": 350, "share": Fraction(1, 4)})
        self.assertEqual([f.source[a:b] for a, b in f.spans], ["2800", "350", "25%"])
        self.assertEqual((f.entity, f.unit, f.measure), ("cheesecake", "slice", "calorie"))
        self.assertEqual(f.format_answer(Fraction(1, 2)), "1/2 of a slice.")
        self.assertEqual(f.format_answer(1), "1 slice.")
        self.assertEqual(f.format_answer(2), "2 slices.")

    def test_roles_are_independent_of_presentation_order(self):
        facts = (self.facts[0], "each segment of the spool has 70 meters", *self.facts[2:])
        for order in itertools.permutations(facts):
            with self.subTest(first=order[0], last=order[-1]):
                frame = bind(". ".join(order))
                self.assertIsNotNone(frame)
                self.assertEqual(frame.inputs, {"whole": 840, "per_unit": 70, "share": Fraction(3, 4)})
                self.assertEqual(frame.unit, "segment")

    def test_changed_inputs_replace_roles_even_when_values_overlap(self):
        prompt = ("Each sheet weighs 25 grams. The whole stack weighs 2,500 grams. "
                  "I used 25% of it. How many sheets did I use?")
        f = bind(prompt)
        self.assertEqual(f.changed_prompt(1200, 50, Fraction(1, 3)),
                         "Each sheet weighs 50 grams. The whole stack weighs 1200 grams. "
                         "I used 1/3 of it. How many sheets did I use?")
        for share in (0, Fraction(1, 3), 1):
            self.assertEqual(bind(f.changed_prompt(1200, 50, share)).inputs,
                             {"whole": 1200, "per_unit": 50, "share": share})

    def test_source_fraction_and_grounded_passive(self):
        base = ("A whole loaf weighs 730.5 grams, 60.25 grams per slice. "
                "{} of the loaf was eaten by Cora. How many slices did Cora eat?")
        for literal, value in (("Half", Fraction(1, 2)), ("a quarter", Fraction(1, 4)),
                               ("three-quarters", Fraction(3, 4)), ("2/5", Fraction(2, 5)),
                               ("12.5 percent", Fraction(1, 8)), ("0.4", Fraction(2, 5))):
            with self.subTest(literal=literal):
                f = bind(base.format(literal))
                self.assertIsNotNone(f)
                self.assertEqual(f.inputs, {"whole": Fraction(1461, 2), "per_unit": Fraction(241, 4),
                                            "share": value})
        self.assertIsNone(bind(base.format("Half").replace(" by Cora", "")))

    def test_anaphora_keeps_provenance_and_distinguishes_siblings(self):
        prompt = ("Each piece of cheesecake contains 50 calories. The entire cheesecake has 500 calories. "
                  "Pat ate half the cake. How many pieces did Pat eat?")
        self.assertEqual(bind(prompt).entity, "cheesecake")
        self.assertIsNone(bind(prompt.replace("half the cake", "half the cupcake")))
        self.assertIsNone(bind(prompt.replace("entire cheesecake", "entire red cheesecake")))
        self.assertIsNone(bind(prompt.replace("Pat ate", "Pat took")))
        self.assertIsNone(bind(prompt.replace("did Pat eat", "did Alex eat")))

    def test_decline_wrong_or_underspecified_requests(self):
        for old, new in (
            ("350 calories", "0 calories"), ("350 calories", "350 grams"), ("25%", "125%"),
            ("25%", "2/0"), ("25%", "several"), ("25%", "roughly 25%"),
            ("Each slice", "Each plate"), ("did Kiley eat", "are left"),
            ("ate 25%", "gave 25%"), ("Kiley eat?", "Kiley eat and why?"),
            ("the cheesecake,", "a different cheesecake,"),
            ("Each slice of cheesecake contains 350 calories.", ""),
            ("2800 calories", "2800 or 3200 calories"), ("2800 calories", "-2800 calories"),
            ("Each slice", "Except on Sunday, each slice"),
            ("Each slice", "Translate this into French: each slice"),
            ("If there", "Two other people arrived. If there"),
            ("Kiley eat?", "Kiley eat? What did she pay?"),
        ):
            with self.subTest(new=new):
                self.assertIsNone(bind(self.course.replace(old, new)))

    def test_measurement_ellipsis_requires_an_explicit_parallel_predicate(self):
        # The bare per-piece amount can precede the whole description. Each
        # quantity still has a unique role and shares a named measurement.
        source = ("One segment supplies 75. The entire reel supplies 900 meters. "
                  "I used half of the reel. How many segments did I use?")
        for phrase in (source, source.replace("One segment supplies 75. The entire reel supplies 900 meters.",
                                               "The entire reel supplies 900 meters. One segment supplies 75.")):
            f = bind(phrase)
            self.assertEqual(f.inputs, {"whole": 900, "per_unit": 75, "share": Fraction(1, 2)})
            self.assertEqual(f.measure, "meter")
            self.assertEqual(f.bindings()["per_unit_measure_source"], "parallel whole predicate")
        self.assertIsNone(bind(source.replace("One segment supplies", "One segment weighs")))
        self.assertIsNone(bind(source.replace("900 meters", "900")))
        self.assertIsNone(bind(source.replace("supplies 75", "supplies 75 grams")))

    def test_measure_symbols_retain_case_and_ownership_is_checked(self):
        prompt = ("My roll weighs 800 Mg. Each segment of my roll weighs 100 mg. "
                  "I used a quarter of it. How many segments did I use?")
        self.assertIsNone(bind(prompt))
        matched = prompt.replace("800 Mg", "800 mg")
        self.assertEqual(bind(matched).measure, "milligram")
        self.assertIsNone(bind(matched.replace("of my roll", "of our roll")))
        self.assertIsNone(bind(matched.replace("my roll weighs 100 mg", "my roll weighs 100 m")))
        self.assertIsNone(bind(matched.replace("800 mg", "800 ms").replace("100 mg", "100 m")))

    def test_a_question_cannot_introduce_an_antecedent_or_a_new_event(self):
        base = ("It weighs 800 grams. Each piece weighs 100 grams. Ian used a quarter. "
                "How many pieces did Ian use?")
        for q in ("How many pieces of a specific unrelated block did Ian use?",
                  "How many pieces of the block are left?", "How many pieces will Ian use?"):
            self.assertIsNone(bind(base.replace("How many pieces did Ian use?", q)))
        for subject in ("it", "It", "someone", "Someone", "one", "One"):
            self.assertIsNone(bind(base.replace("Ian used", subject + " used").replace("did Ian", "did she")))
