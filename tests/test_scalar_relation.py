from fractions import Fraction
import unittest
from unittest.mock import patch
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_ram import RamAdmissions
import moc_scalar_relation as relation


def witness(value, ident):
    return {"answer":f"My calculation gives {value}. RESULT = {value}","id":ident,
            "finish_reason":"eos","teacher_adapter":"native","prompt_rows":29,"decode_rows":12}


class ScalarRelations(unittest.TestCase):
    prompt = r"If $\|\mathbf{v}\| = 4,$ then find $\mathbf{v} \cdot \mathbf{v}.$"
    answer = r"The dot product is \(\mathbf{v}\cdot\mathbf{v}=4^2=16\)."

    def test_binding_preserves_symbol_and_metric(self):
        for prompt in (
            "If ‖v‖ = 3, compute V · v.",
            "If ‖q‖ = -2, find q · q.",
            "A vector v has length 4. What is v with itself?",
            "A vector v has Manhattan norm 4. What is v dotted with itself?",
            "A vector v has length 4. What is v dotted with itself and then doubled?",
            "If q · q = 16, find ‖q‖.",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(relation.bind(prompt))
        self.assertEqual(relation.bind(self.prompt), ("v", Fraction(4)))
        self.assertEqual(relation.bind("A real vector t has Euclidean norm 2.5. Compute the dot product of t and t."),
                         ("t", Fraction(5, 2)))

    def test_background_reviewer_offers_scoped_math_in_an_empty_store(self):
        import moc_router_text
        with TemporaryDirectory() as temp:
            source = {"prompt": self.prompt, "teacher_answer": self.answer, "teacher_id": "source",
                      "id": "job", "store": temp, "teacher_finish": "eos"}
            choices = iter(["basic_math", "n*n", "D", "C"])
            def nomination(question, options):
                picked = next(choices)
                self.assertIn(picked, options)
                return picked
            with patch.object(relation, "worked_probe", side_effect=[witness(9,"a"), witness(64,"b")]):
                result = moc_router_text.teach(source, nomination)
            self.assertEqual(result["decision"], "admitted")
            self.assertTrue(RamAdmissions(Path(temp)).lookup_execution(relation.CONTRACT)["numeric_qualified"])

    def test_rejects_wrong_primary_or_contrast(self):
        item = {"prompt": self.prompt, "teacher_answer": self.answer, "teacher_id": "source", "id": "review"}
        self.assertTrue(relation.source_claim(self.answer, 16))
        worked = "Euclidean length = sqrt(t · t) = 3, so t · t = 3² = 9. RESULT = 9"
        self.assertTrue(relation.source_claim(worked,9,given_norm=3,symbol="t"))
        self.assertFalse(relation.source_claim(worked.replace("= 3,", "= 4,"),9,given_norm=3,symbol="t"))
        self.assertFalse(relation.source_claim(worked.replace("sqrt(t · t)", "sqrt(q · q)"),9,given_norm=3,symbol="t"))

        for answer in ("The answer is 15. The answer is 16.", "The answer is -16.", "It could be 16.",
                       "4^2=16. The answer is 17.", "It is approximately 16.", "The norm is 4."):
            self.assertFalse(relation.source_claim(answer, 16), answer)
        with TemporaryDirectory() as temp:
            store = RamAdmissions(Path(temp))
            wrong = iter(["n*n", "B"])
            with patch.object(relation, "worked_probe", return_value=witness(99,"a")):
                result = relation.teach(item, store, "basic_math", lambda *_: next(wrong))
            self.assertEqual(result["decision"], "withheld")
            self.assertIsNone(store.lookup_execution(relation.CONTRACT))
            result = relation.teach(item, store, "basic_math", lambda *_: "n+n")
            self.assertEqual(result["decision"], "withheld")
            right = iter(["n*n", "D", "C"])
            with patch.object(relation, "worked_probe", side_effect=[witness(9,"a"), witness(64,"b")]):
                result = relation.teach(item, store, "basic_math", lambda *_: next(right))
            self.assertEqual(result["decision"], "admitted")
            reopened = RamAdmissions(Path(temp))
            run = {}
            self.assertTrue(relation.handle("If ‖x‖ = 0.5, find x · x.", reopened, run,
                                            lambda *a: None, lambda *a, **k: None))
            self.assertTrue(run["answer"].startswith("0.25."), run)
            self.assertEqual(run["compiled_graph"]["nodes"][-1]["inputs"], [0, 0])


if __name__ == "__main__":
    unittest.main()
