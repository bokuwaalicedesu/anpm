import sys
from math import gcd
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_linear_factor as factor


class IntegerFactorTests(unittest.TestCase):
    def test_integer_identity_and_primitive_terms_for_signed_coefficients(self):
        graph = factor.program("gcd(a,b)", "(g,a/g,b/g)")
        for a in range(-15, 16):
            for b in range(-15, 16):
                if not a or not b:
                    continue
                frame = factor.Binomial(a, "t", b)
                g = gcd(a, b)
                answer = factor.execute(graph, frame)
                self.assertEqual(answer, factor.render_form(frame, (g, a // g, b // g)))
                self.assertTrue(factor.valid_factors(frame, (g, a // g, b // g)))
                if g > 1:
                    self.assertTrue(factor.source_claim(answer, frame), answer)

    def test_worker_proposed_graph_is_packed_and_reopens_for_new_values(self):
        from moc_ram import RamAdmissions
        from moc_graph_codec import pack_graph

        with TemporaryDirectory() as temp:
            store = RamAdmissions(Path(temp))
            item = {
                "id": "job",
                "teacher_id": "source",
                "prompt": "Factor 45x + 30.",
                "teacher_answer": "The result is 15(3x+2).",
            }
            choices = iter(["gcd(a,b)", "(g,a*g,b*g)"])

            def nominate(question, labels):
                choice = next(choices)
                self.assertIn(choice, labels)
                return choice

            replies = [
                {
                    "id": str(i),
                    "finish_reason": "eos",
                    "teacher_adapter": "native",
                    "prompt_rows": 50,
                    "decode_rows": 10,
                    "answer": answer,
                }
                for i, answer in enumerate(["14(2j - 3)", "6(3j + 8)", "-7(2j-3)"])
            ]
            with patch("moc_scalar_relation.worked_probe", side_effect=replies):
                result = factor.teach(item, store, "basic_math", nominate)
            self.assertEqual(
                result["factor_selection"]["chosen_before_confirmation"],
                ["gcd(a,b)", "(g,a/g,b/g)"],
            )
            self.assertEqual(result["decision"], "admitted")
            record = RamAdmissions(Path(temp)).lookup_execution(factor.CONTRACT)
            self.assertTrue(record["numeric_qualified"])
            nodes, edges = pack_graph(record["graph"], record["program"])
            self.assertEqual(len(nodes) + len(edges), 17)
            self.assertEqual(
                factor.execute(record["graph"], factor.Binomial(14, "q", -49)),
                "7(2q - 7)",
            )

    def test_conflicting_postselection_response_cannot_promote(self):
        from moc_ram import RamAdmissions

        with TemporaryDirectory() as temp:
            store = RamAdmissions(Path(temp))
            item = {
                "id": "job",
                "teacher_id": "source",
                "prompt": "Factor 45x + 30.",
                "teacher_answer": "15(3x+2)",
            }
            proposals = iter(["abs(a)", "(g,a/g,b)"])
            replies = [
                {
                    "id": str(i),
                    "finish_reason": "eos",
                    "teacher_adapter": "native",
                    "prompt_rows": 30,
                    "decode_rows": 10,
                    "answer": a,
                }
                for i, a in enumerate(["14(2j-3)", "6(3j+8)", "7(2j+3)"])
            ]
            with patch("moc_scalar_relation.worked_probe", side_effect=replies):
                result = factor.teach(
                    item, store, "basic_math", lambda *_: next(proposals)
                )
            self.assertEqual(result["decision"], "withheld")
            self.assertIsNone(store.lookup_execution(factor.CONTRACT))

    def test_final_conflict_and_wrong_symbol_require_abstention(self):
        frame = factor.Binomial(28, "j", -42)
        worked = "28j - 42 = 2(7j - 21)? Wait. Final answer: 14(2j - 3)."
        self.assertIsNone(factor.read_factors(worked, frame))
        self.assertEqual(factor.explicit_final(worked, frame), (14, 2, -3))
        self.assertIsNone(
            factor.explicit_final(worked + " Final answer: 14(2j+3).", frame)
        )

    def test_explicit_alternative_needs_different_subject_and_exact_expansion(self):
        f = factor.Binomial(18, "z", -30)
        main = r"\(18z - 30 = 6(3z - 5)\)."
        other = r"If you meant \(18k^2 - 30\), that would be \(6(3k^2 - 5)\)."
        text = main + "\n\n" + other
        self.assertEqual(factor.certified_factors(text, f), (6, 3, -5))
        for invalid in (
            text.replace("3k^2 - 5", "3k^2 + 5"),
            text.replace("18k^2", "18z").replace("3k^2", "3z"),
            main + " Unless you mean another case. 6(3z-5).",
            main + " If you meant 18k^2-30, that would be 6(3z-5).",
            text.replace("18z - 30", "18z - 31"),
            main + " First use 6(3z+5). Then 6(3z-5).",
        ):
            self.assertIsNone(factor.certified_factors(invalid, f), invalid)

    def test_reversed_display_order_preserves_signed_coefficients(self):
        frame=factor.Binomial(-14,"r",21)
        self.assertEqual(factor.certified_factors("-14r+21=7(3-2r)",frame),(7,-2,3))
        self.assertEqual(factor.certified_factors("-14r+21=-7(-3+2r)",frame),(7,-2,3))
        for mismatch in ("7(-3-2r)", "7(3+2r)", "7(3-2t)", "7(3-2r)-1", "7(3-2r^2)"):
            self.assertIsNone(factor.certified_factors(mismatch,frame),mismatch)

    def test_full_request_and_full_factor_are_required(self):
        frame = factor.bind(r"Factor the following expression: $45x+30$.")
        self.assertEqual(frame, factor.Binomial(45, "x", 30))
        for prompt in (
            "Expand 15(3x+2).",
            "Evaluate 45x + 30 when x = 4.",
            "Factor x^2 + 3.",
            "Factor 6x + 3y.",
            "Factor 7.5x + 5.",
            "Factor 5x*x+2.",
            "Factor 12x+3 and report the value at x=0.",
        ):
            self.assertIsNone(factor.bind(prompt), prompt)
        for response in (
            "5(9x+6)",
            "15(3x+4)",
            "15(3y+2)",
            "15(3x+2)^2",
            "15(3x+2)+15(3x+2)",
            "2*15(3x+2)",
            "15(3x+2) or possibly 5(9x+6)",
        ):
            self.assertFalse(factor.source_claim(response, frame), response)
        self.assertTrue(
            factor.source_claim(r"Thus the result is \(\boxed{15(3x+2)}\).", frame)
        )
        with self.assertRaises(ValueError):
            factor.program("abs(b)", "(g,a/g,b/g)")
        with self.assertRaises(ValueError):
            factor.program("gcd(a,b)", "(g,b/g,a/g)")


if __name__ == "__main__":
    unittest.main()
