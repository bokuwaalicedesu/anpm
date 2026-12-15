"""Synthetic mechanism tests. The study separately measures native Inkling evidence."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moc_ram import RamAdmissions
from moc_discrete_relation import bind, handle, evaluate, PROGRAMS, key, pack, unpack
import moc_discrete_teacher as teacher

M = "multiple"
P = "power_digit"
RAW = dict(
    MAX=["choose the greatest integer", "select the largest value"],
    STEP=["a multiple of", "divisible by"],
    LIMIT=["strictly below", "strictly less than", "not exceeding"],
)
V = teacher.compile_terms(M, RAW)
W = teacher.compile_terms(
    P,
    dict(DIGIT=["digit", "last digit", "tens digit", "units digit"]),
    ["to the power of"],
    ["ones place"],
)
Q = "What is the largest multiple of 7 less than 50?"


def ask(q, store):
    def callback(*args, **kwargs):
        pass

    result = {}
    return result if handle(q, store, result, callback, callback) else None


class DiscreteRelation(unittest.TestCase):
    def test_structural_guards(self):
        self.assertEqual(
            bind(M, V, "Which is the greatest integer below 27 divisible by 9?"),
            (9, 27),
        )
        for text in (
            "What is the largest multiple of 50 less than 7?",
            Q.replace("less than", "not exceeding"),
            Q.replace("less than", "less than or equal to"),
            Q.replace("largest", "second largest"),
            Q.replace("largest", "smallest"),
            Q.replace("7", "-7"),
            Q.replace("7", "07"),
            Q.replace("7", "0"),
            Q + " Why?",
        ):
            self.assertIsNone(bind(M, V, text), text)

    def test_power_syntax(self):
        for exp in ("$4^{123}$", "4^123", "4 to the power of 123", r"\(4^{123}\)"):
            self.assertEqual(bind(P, W, "Give me the last digit of " + exp), (4, 123))
        self.assertEqual(
            bind(P, W, "Which digit is in the ones place of 9^32?"), (9, 32)
        )
        for exp in (
            "-4^123",
            "0^0",
            "4^123.4",
            "4^123%",
            "$4^123",
            "4^{123",
            "4^12^3",
            "4.12",
        ):
            self.assertIsNone(bind(P, W, "Which is the units digit of " + exp))
        for name in (
            "digit",
            "tens digit",
            "first digit",
            "last digits",
            "last two digits",
        ):
            self.assertIsNone(bind(P, W, "Find the " + name + " of 3^6."))

    def test_numeric_oracles(self):
        for i in range(1, 30):
            for j in range(i + 1, 100):
                self.assertEqual(evaluate(M, PROGRAMS[M], i, j), max(range(i, j, i)))
                self.assertEqual(evaluate(P, PROGRAMS[P], i, j), int(str(i**j)[-1]))
        self.assertEqual(evaluate(P, PROGRAMS[P], 0, 999999999), 0)
        with self.assertRaises(ValueError):
            evaluate(P, bytes([7]), 2, 3)

    def test_decode_restart_and_teacher_disagreement(self):
        with TemporaryDirectory() as path:
            store = RamAdmissions(Path(path))
            self.assertIsNone(ask(Q, store))
            item = dict(
                prompt=Q, teacher_answer="49", teacher_finish="eos", teacher_id="test"
            )

            def trial(a, b, y):
                return dict(
                    question=Q.replace("7", str(a)).replace("50", str(b)),
                    pair=(a, b),
                    value=y,
                )

            probes = [trial(4, 20, 20), trial(7, 25, 21), trial(3, 18, 15)]
            with (
                patch.object(
                    teacher,
                    "identify",
                    return_value=("test", dict(task=M, first="7", second="50")),
                ),
                patch.object(teacher, "words", return_value=RAW),
                patch.object(teacher, "checked_inputs", return_value=probes),
            ):
                self.assertEqual(
                    teacher.qualify(item, store, "prose")["decision"], "withheld"
                )
                self.assertIsNone(store.lookup(key(M)))
                probes[0]["value"] = 16
                self.assertEqual(
                    teacher.qualify(item, store, "prose")["decision"], "admitted"
                )
            restored = RamAdmissions(Path(path))
            row = ask(Q.replace("50", "49"), restored)
            self.assertEqual(row["answer"], "42")
            self.assertEqual((row["prompt_rows"], row["decode_rows"]), (0, 0))
            packed = pack(M, V)
            self.assertEqual(unpack(M, packed), V)
            with self.assertRaises(ValueError):
                unpack(P, packed)
