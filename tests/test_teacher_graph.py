from pathlib import Path
import sys
import unittest
from fractions import Fraction
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_teacher_graph import compile_teacher, execute


def compile_answer(expression, result="220", operation="increased_final"):
    teacher = {"route": "inkling", "id": "test", "finish_reason": "eos", "prompt_rows": 4,
               "answer": f"{result} litres\n{expression} = {result} litres"}
    bindings = {"base": "200", "rate": "10", "unit": "litres", "operation": operation}
    return compile_teacher(teacher, bindings)[0]


class TeacherGraphTest(unittest.TestCase):
    def test_edges_follow_teacher_and_share_base(self):
        a = compile_answer("200 + 200 * 0.1")
        b = compile_answer("200 * (1 + 10 / 100)")
        self.assertNotEqual(a["nodes"], b["nodes"])
        base = next(i for i, n in enumerate(a["nodes"]) if n["op"] == "base")
        self.assertEqual(sum(n["inputs"].count(base) for n in a["nodes"]), 2)
        for g in (a, b):
            self.assertEqual(execute(g, {"base": "320", "rate": "6.25", "unit": "kg"})[1], 340)

    def test_changed_input_detects_spurious_correct_results(self):
        for source in ("220", "200+20", "200 + 10 + 10", "200 * (1 + 10/100) + (10 - 10)/0",
                       "max(200,220)", "200 + 10**2/5"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                compile_answer(source)

    def test_compiler_handles_loss_and_remaining(self):
        for graph, result in ((compile_answer("200 * 0.1", "20", "amount_lost"), "4.5"),
                              (compile_answer("200 * 0.90", "180", "remaining"), "40.5")):
            self.assertEqual(execute(graph, {"base": "45", "rate": "10", "unit": "kg"})[1], Fraction(result))

    def test_reject_invalid_graph_operand(self):
        graph = compile_answer("200 + 200 * 0.1")
        graph["nodes"][-1]["inputs"][0] = -1
        with self.assertRaises(ValueError):
            execute(graph, {"base": "20", "rate": "10"})
