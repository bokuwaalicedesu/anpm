from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_admission import RamAdmissions
import moc_router_text
import moc_repeated_choices as choices

QUESTION = ("A code has 5 positions and 4 letters. Letters may repeat. All positions must be filled. "
            "How many codes are possible?")


def witness(i,value):
    return dict(id=str(i),answer=f"RESULT = {value}",teacher_adapter="native",teacher_provider="Inkling 2 Mini",
                prompt_rows=20,decode_rows=9,finish_reason="eos")


class RepeatedChoices(unittest.TestCase):
    def test_position_and_choice_roles(self):
        self.assertEqual(choices.bind(QUESTION),choices.Dimensions(4,5))
        self.assertEqual(choices.bind(QUESTION.replace("5 positions and 4 letters","4 letters and 5 positions")
                       .replace("Letters may repeat","Repetition is permitted")),choices.Dimensions(4,5))
        for scoped in (QUESTION.replace("Letters may repeat","Colours may repeat"),
                       QUESTION.replace("Letters may repeat","Letters may not repeat"),
                       QUESTION.replace("must be filled","may be empty"),
                       QUESTION.replace("5 positions","500 positions"), QUESTION+" The middle letter is B.",
                       QUESTION.replace("How many codes are possible?","How many codes are palindromes?"),
                       QUESTION.replace("5 positions","5 groups"), QUESTION.replace("Letters may repeat. ","")):
            self.assertIsNone(choices.bind(scoped),scoped)

    def test_require_one_occupant_of_the_correct_kind(self):
        invalid = [
            "A code has 3 positions. Each position must hold 4 symbols. Symbols can repeat. How many codes are possible?",
            "A code uses 3 positions and 4 colors. Colors can repeat. Each position contains one letter. How many codes are possible?",
            "A code has 3 slots. Each slot has 8 letters. Letters can repeat. All slots must be filled. How many codes are possible?",
            QUESTION.replace("4 letters", "4 pegs").replace("Letters may repeat", "Pegs may repeat")]
        for prompt in invalid:
            self.assertIsNone(choices.bind(prompt), prompt)
        explicit = "A code has 3 positions. Each position must hold one of 4 symbols. Symbols can repeat. How many codes are possible?"
        self.assertEqual(choices.bind(explicit),choices.Dimensions(4,3))
        self.assertEqual(choices.bind(QUESTION.replace("All positions must be filled", "Each position contains one letter")),choices.Dimensions(4,5))

    def test_limits_apply_before_any_power(self):
        self.assertIsNone(choices.bind(QUESTION.replace("5 positions", ("9"*6000)+" positions")))
        for c,s in [(1,17),(33,1),(0,2),(-7,9),(4,100000),(True,2)]:
            with self.assertRaises(ValueError):
                choices.Dimensions(c,s)
        self.assertEqual(choices.execute(choices.graph(),choices.Dimensions(32,16)),32**16)

    def test_provenance_and_unique_program_before_confirmation(self):
        source=dict(prompt=QUESTION,teacher_answer="The answer is 1024.",teacher_id="source",id="job",
                    teacher_adapter="native",teacher_finish="eos")
        for samples,expected in (([witness(1,9),witness(2,16),witness(3,64)],"admitted"),
                                 ([witness(1,9),witness(2,16),witness(2,64)],"withheld"),
                                 ([witness(1,9),witness(2,16),witness(3,65)],"withheld")):
            with self.subTest(last=samples[-1]),TemporaryDirectory() as temp:
                with patch("moc_scalar_relation.worked_probe",side_effect=samples):
                    result=moc_router_text.teach({**source,"store":temp}, lambda _q,_l:"basic_math")
                self.assertEqual(result["decision"],expected)
                self.assertEqual(result["choice_selection"]["chosen_before_confirmation"],"choices ** slots")
                record=RamAdmissions(Path(temp)).lookup_execution(choices.CONTRACT)
                if expected=="admitted":
                    self.assertEqual(choices.execute(record["graph"],choices.Dimensions(6,2)),36)
                else:
                    self.assertIsNone(record)

    def test_labeled_result_ends_at_line_boundary_and_preserves_worked_arithmetic(self):
        self.assertIsNone(choices.conclusion("RESULT = 1024\nFive choices give 5^4 = 625.\n\nRESULT = 625"))
        self.assertEqual(choices.conclusion("RESULT = 36\nThere are six choices for two positions.\nRESULT = 36"),36)
        self.assertEqual(choices.conclusion("RESULT = 243Each position has three alternatives.\nRESULT = 243"),243)
        self.assertEqual(choices.conclusion("Number of codes = 3 × 3 = 9\nRESULT = 9"),9)
        self.assertIsNone(choices.conclusion("Number of codes = 2 × 4 = 8\nRESULT = 9"))
        self.assertIsNone(choices.conclusion("RESULT = -9\nRESULT = 9"))
        self.assertIsNone(choices.conclusion("RESULT = 9.5\nRESULT = 9"))

    def test_reject_wrong_source_result_and_conflicting_claims(self):
        self.assertIsNone(choices.conclusion("Answer: 36. RESULT = 35"))
        self.assertIsNone(choices.conclusion("Maybe the answer is 8."))
        self.assertIsNone(choices.conclusion("Number of codes = 12; RESULT = 13"))
        with TemporaryDirectory() as temp,patch("moc_scalar_relation.worked_probe",side_effect=AssertionError("unreachable")):
            result=choices.qualify(dict(prompt=QUESTION,teacher_answer="RESULT = 17",teacher_id="id",id="job"),
                                   RamAdmissions(Path(temp)),"basic_math")
            self.assertEqual(result["decision"],"withheld")

if __name__=="__main__":
    unittest.main()
