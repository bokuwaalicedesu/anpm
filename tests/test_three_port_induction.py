import tempfile
import unittest
from unittest.mock import patch

from moc_ram import RamAdmissions
from moc_three_port_calculus import (
    evaluate,
    infer,
    parse,
    programs,
    substitute,
    supported_code,
    graph,
    VERSION,
)
from moc_three_port_induction import handle
from moc_three_port_teacher import solve, polarity


class ThreeInputs(unittest.TestCase):
    subject = (
        "After 6 cycles with the blue line making 4 widgets per cycle and green line "
        "making 7 widgets per cycle, what is the total?"
    )

    def test_reordered_dimensions(self):
        q = self.subject
        _, ports, order, forms = parse(q)
        self.assertEqual(order, (1, 2, 0))
        self.assertEqual(forms, ("widget", "widgets"))
        for s in ports:
            self.assertEqual(int(q[s["start"] : s["end"]]), s["value"])
        self.assertEqual(
            [evaluate(c, ports) for c in programs(order)], [66, -18, 18, 18]
        )

    def test_independent_reversal_required(self):
        q = self.subject
        order = parse(q)[2]
        poses = [dict(prompt=q, value=18)]
        self.assertEqual(len(infer(order, poses)), 2)
        poses.append(dict(prompt=substitute(q, [8, 2, 3]), value=18))
        self.assertEqual(infer(order, poses), [programs(order)[-1]])
        poses.append(dict(prompt=substitute(q, [1, 1, 5]), value=1))
        self.assertEqual(infer(order, poses), [])

    def test_bad_numbers_and_units(self):
        for term in ["0", "-1", "- 1", "+1", "1/2", "02", "1.4", "1000000"]:
            self.assertIsNone(parse(self.subject.replace("6 cycles", term + " cycles")))
        for altered in ["6 days", "6", "six cycles"]:
            self.assertIsNone(parse(self.subject.replace("6 cycles", altered)))
        self.assertIsNone(parse(self.subject.replace("7 widgets", "7 lamps")))
        self.assertIsNone(parse(self.subject + " How does it work?"))

    def test_contract_and_guard(self):
        q = self.subject
        key, ports, order, _ = parse(q)
        code = programs(order)[0]
        self.assertFalse(supported_code(b"\x00\x01\x20\x01\x22"))
        self.assertNotEqual(parse(q.replace("total", "difference"))[0], key)
        self.assertEqual(parse(substitute(q, [1, 3, 1]))[0], key)
        with tempfile.TemporaryDirectory() as path:
            store = RamAdmissions(path)
            kw = {
                "run": {},
                "stage": lambda *a, **k: None,
                "admission": lambda *a, **k: None,
            }
            self.assertFalse(handle(q, store, **kw))
            proof = dict(teacher_request_id="test", validation="test")
            store.admit(
                key, [VERSION, code.hex(), "widget", "cycles", "blue", "green"], proof
            )
            self.assertFalse(handle(q, store, **kw))
            store.admit(graph(code), [VERSION, code.hex()], proof)
            self.assertTrue(handle(substitute(q, [1, 3, 1]), store, **kw))
            self.assertEqual(kw["run"]["answer"], "4 widgets")
            self.assertFalse(handle(q.replace("total", "difference"), store, **kw))

    def test_grounded_contrast(self):
        self.assertEqual(
            polarity(self.subject, dict(condition="difference", opposite="total")),
            ("total", "difference"),
        )
        for condition in ("per cycle", "missing", "total ratings", "unrelated"):
            with self.assertRaises(ValueError):
                polarity(self.subject, dict(condition=condition, opposite="inverse"))

    def test_malformed_teacher(self):
        for text in (
            "RESULT = 2 widgetsRESULT = 3 widgets",
            "RESULT = 2",
            "RESULT = 2.5 widgets",
            "RESULT = 2 widgets or 3 widgets",
        ):
            with patch("moc_three_port_teacher.call", return_value=("id", text)):
                with self.assertRaises(ValueError):
                    solve(None, "independent", self.subject)
        with patch(
            "moc_three_port_teacher.call",
            return_value=("id", "RESULT = 2 widgetsRESULT = 2 widgets"),
        ):
            self.assertEqual(solve(None, "independent", self.subject)["value"], 2)


if __name__ == "__main__":
    unittest.main()
