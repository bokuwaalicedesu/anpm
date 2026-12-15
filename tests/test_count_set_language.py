"""Regressions for cardinality, scope and semantic role placement."""
import unittest
from moc_count_character_sets import atoms,population
from moc_count_set_language import SetReader


def test_reader():
    vocabulary={"length":["length"],"permit":[],"auxgoal":["be formed"]}
    slots=dict(alphabet=["alphabet"],pos=["position"],elem=["symbol"],make=["form"],total=["how many"],
               repeat_noun=["repetition","repeat"],allow=["allowed"])
    return SetReader(dict(formal=dict(types={"string":{"plural":"strings"}},slots=slots,vocab=vocabulary,elements={}),
                    notation={"braces":["example"]},coordinate={"ordered pair":{"plural":"ordered pairs","arity":2,"receipts":["example"]}},letters={}))


class TestFiniteLanguage(unittest.TestCase):
    def setUp(self):self.reader=test_reader()
    def test_members_are_not_cardinal_operands(self):
        out=self.reader.read("How many strings of length 4 over {1,3,0} are possible?")
        self.assertEqual((out[0].choices,out[0].slots),(3,4))
        self.assertEqual(out[1]["choices"]["members"],["1","3","0"])
    def test_fixed_arity_without_any_numerals(self):
        out=self.reader.read("How many ordered pairs over {A,M,R} are possible?")
        self.assertEqual((out[0].choices,out[0].slots),(3,2))
    def test_whole_question_qualifies(self):
        for suffix in (" The entries have to differ."," Only count pairs beginning with M."," Can you list them as well?"):
            with self.subTest(suffix=suffix):
                self.assertIsNone(self.reader.read("How many ordered pairs over {A,M,R} are possible?"+suffix))
    def test_ambiguous_alphabets(self):
        for s in ("A, A","A, a","A..Z","A, B, ...","A, Beta"):
            self.assertIsNone(atoms(s))
        self.assertIsNone(population("over {A,B} or over {B,C}",{"braces":True}))

if __name__=="__main__":unittest.main()
