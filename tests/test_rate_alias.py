"""Checks for amount inheritance and exact-unit guarding at inference."""

import tempfile
import unittest
from moc_rate_alias import shape, change, explicit_question, handle
from moc_three_port_calculus import parse, programs, graph, VERSION
from moc_ram import RamAdmissions


class RateAlias(unittest.TestCase):
    example = "Two panels deliver 8 and 7 kilojoules per cycle. What is the combined energy in 3 cycles?"

    def test_inherited_unit_and_the_span(self):
        _, ports, order, base = shape(self.example)
        self.assertTrue(ports[0]["inherited"])
        self.assertEqual(ports[0]["unit"], ports[1]["unit"])
        self.assertEqual(base, "cycle")
        for p in ports:
            self.assertEqual(int(self.example[p["start"] : p["end"]]), p["value"])
        expanded = explicit_question(self.example, ports, order, "kilojoule", "cycle")
        self.assertEqual(parse(expanded)[3], ("kilojoule", "kilojoules"))
        self.assertIsNone(shape(expanded))

    def test_unit_and_scope_guard(self):
        base, ports, order, _ = shape(self.example)
        with tempfile.TemporaryDirectory() as d:
            store = RamAdmissions(d)
            proof = dict(teacher_request_id="fixture", validation="fixture")
            code = programs(order)[0]
            store.admit(
                base,
                [VERSION, code.hex(), "kilojoule", "panel A", "panel B", "duration"],
                proof,
            )
            args = dict(
                run={}, stage=lambda *args: None, admission=lambda *args, **kwargs: None
            )
            self.assertFalse(handle(self.example, store, **args))
            store.admit(graph(code), [VERSION, code.hex()], proof)
            self.assertTrue(handle(change(self.example, (12, 3, 1)), store, **args))
            self.assertEqual(args["run"]["answer"], "15 kilojoules")
            for old, new in [
                ("and", "or"),
                ("per cycle", "per day"),
                ("3 cycles", "2 seconds"),
                ("deliver", "might deliver"),
                ("combined", "first panel's"),
            ]:
                self.assertFalse(handle(self.example.replace(old, new), store, **args))
            self.assertFalse(handle("I am unsure. " + self.example, store, **args))

    def test_abbreviation_uses_both_names_and_denominator(self):
        q = "Blue uses 4 kj/s and red uses 3 kj/s. What is the total amount over 8 seconds?"
        self.assertTrue(shape(q))
        self.assertIsNone(shape(q.replace("4 kj/s", "4 kj/h")))
        self.assertIsNone(shape(q.replace("4 kj/s", "-4 kj/s")))
        self.assertNotEqual(shape(q)[0], shape(q.replace("kj/s", "kj/h"))[0])


if __name__ == "__main__":
    unittest.main()
