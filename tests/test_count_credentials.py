"""Boundary regressions for the teacher-qualified finite credential reader."""
import unittest

from moc_count_code_domain import CredentialReader, set_population


def reader():
    return CredentialReader({
        "types":{"password":{"plural":"passwords"}},
        "notation":["braces","brackets"],
        "sets":{"binary digits":{"members":["0","1"]}},
        "ranges":{"to":[],"through":[]},
        "slots":{"elem":["character","symbol"],"pos":["position","slot"],
                 "allow":["allowed","permitted"],"repeat_noun":["repetition"],
                 "make":["make"],"total":["how many"]},
        "marks":["digit","digits"],
    })


class CredentialTests(unittest.TestCase):
    def test_alphabet_supplies_a_population(self):
        query="How many four-character passwords are possible using {A, B, C} with repetition allowed?"
        result=reader().read(query)
        self.assertEqual((result[0].choices,result[0].slots),(3,4))
        span=result[1]["choices"]
        self.assertEqual(query[span["start"]:span["end"]],"{A, B, C}")

    def test_deny_uncertain_restricted_or_different_task(self):
        base="How many 3-digit passwords are possible using {2, 4}"
        for ending in (" if passwords may repeat?"," if no digits may repeat?",
                       " if digits may repeat only on Tuesday?"," with repetition allowed? Give one example.",
                       " if it is undecided whether digits may repeat?"," if digits may repeat and the last digit must be 2?"):
            with self.subTest(ending=ending):self.assertIsNone(reader().read(base+ending))

    def test_code_name_does_not_resolve_leading_zero(self):
        q="How many 3-digit passwords are possible using binary digits with repetition allowed"
        self.assertIsNone(reader().read(q+"?"))
        result=reader().read(q+" and a leading zero is allowed?")
        self.assertEqual((result[0].choices,result[0].slots),(2,3))
        self.assertIsNone(reader().read(q+" and a leading zero is forbidden?"))

    def test_range_requires_signed_meaning(self):
        self.assertIsNone(set_population("2 to 8",{"ranges":{"to":[]}}))
        self.assertIsNone(set_population("2 through 8",{"ranges":{}}))
        self.assertEqual(set_population("2 through 8",{"ranges":{"through":[]}})[2],list("2345678"))
        self.assertIsNone(set_population("2 through 8 and 3 through 7",{"ranges":{"through":[]}}))

    def test_unlearned_credential_and_incompatible_alphabet(self):
        q="How many three-digit passwords are possible using {A, B} if digits may repeat?"
        self.assertIsNone(reader().read(q))
        self.assertIsNone(reader().read(q.replace("passwords","passes").replace("{A, B}","{5, 7}")))
