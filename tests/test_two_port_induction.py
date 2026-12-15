from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import moc_two_port_frames as pairs
import moc_two_port_teacher as coach
import moc_fixed_price as written
from moc_admission import admission_store, Admissions
from moc_ram import RamAdmissions

Q = "The model costs $32 and another model costs 2 times as much. How much for both?"


def noop(*args, **kwargs):
    pass


def resolve(question, root):
    data = {}
    for reader in (pairs, written):
        if reader.handle(question, root, data, noop, noop):
            return data


class TwoPortLearners(unittest.TestCase):
    def test_store_directory_and_old_named_file(self):
        with TemporaryDirectory() as path:
            self.assertIsInstance(admission_store(Path(path)), RamAdmissions)
            self.assertIsInstance(
                admission_store(str(Path(path) / "study.db")), Admissions
            )

    def test_ordinal_syntax_and_scope(self):
        q = "Find the last digit of 8 to the 411th power."
        g, slots, w = pairs.parse(q)
        self.assertFalse(w)
        self.assertEqual(pairs.parse(pairs.replace(q, slots, (15, 21)))[0], g)
        for n in (2, 3, 12, 13, 33, 4, 111, 112):
            self.assertEqual(
                pairs.inputs(
                    pairs.parse(pairs.replace(q, slots, (9, n))), "power_digit", 0
                )[1],
                (9, n),
            )
        for bad in ("411st", "-411th", "411.5th", "0411th", "1 or 2"):
            self.assertIsNone(pairs.parse(q.replace("411th", bad)))
        self.assertNotEqual(pairs.parse(q.replace("last", "first"))[0], g)
        self.assertIsNone(pairs.parse(Q.replace("2 times", "$2 times")))
        self.assertIsNone(written.parse(Q.replace("2 times", "two times plus tax")))

    def test_visible_money_claim(self):
        self.assertEqual(
            coach.claim("Computed = $2,000.\nThe two cost $2,000 together.", True), 2000
        )
        self.assertEqual(
            coach.claim("Both are **$550** including the initial $50.", True), 550
        )
        for answer in (
            "Computed = $2,000.\nThe two cost $2,100 together.",
            "**$20** and **$50**",
            "Computed = $2,000.01.\nThey cost $2,000 together.",
        ):
            self.assertIsNone(coach.claim(answer, True))
        self.assertIsNone(coach.claim("It is 5.\nIt is 6.", False))

    def test_graph_first_link_second_and_reopen(self):
        with TemporaryDirectory() as path:
            store = RamAdmissions(path)
            item = dict(
                prompt=Q,
                teacher_answer="The two together cost $96.",
                teacher_finish="eos",
                teacher_id="example",
            )
            plan = dict(first="32", second="2", task="BOTH")
            with (
                patch.object(coach, "propose", return_value=("u", plan)),
                patch.object(
                    coach,
                    "worked",
                    side_effect=[("a", 115), ("b", 155), ("c", 93), ("d", 55)],
                ),
            ):
                self.assertEqual(
                    coach.qualify(item, store, "basic_math")["decision"], "admitted"
                )
            item["prompt"] = Q.replace("2 times", "twice")
            with (
                patch.object(coach, "propose", return_value=("u", plan)),
                patch.object(
                    written,
                    "propose",
                    return_value=("v", dict(word="twice", value="2")),
                ),
                patch.object(
                    coach,
                    "worked",
                    side_effect=[("a", 69), ("b", 93), ("c", 128), ("d", 55)],
                ),
            ):
                self.assertEqual(
                    written.qualify(item, store, "basic_math")["decision"], "admitted"
                )
            store = RamAdmissions(path)
            self.assertEqual(
                resolve(Q.replace("$32", "$9").replace("2 times", "5 times"), store)[
                    "answer"
                ],
                "$54.00",
            )
            self.assertEqual(
                resolve(item["prompt"].replace("$32", "$45"), store)["answer"],
                "$135.00",
            )
            for q in (
                Q + " Round it.",
                Q.replace("2 times", "1 times"),
                Q.replace("both", "one"),
                item["prompt"].replace("twice", "thrice"),
                item["prompt"].replace("$32", "$32.50"),
            ):
                self.assertIsNone(resolve(q, store))
            self.assertEqual(len(list((Path(path) / "context-links").glob("*.acl"))), 2)

    def test_wrong_contrast_abstains_without_writes(self):
        with TemporaryDirectory() as path:
            store = RamAdmissions(path)
            item = dict(
                prompt=Q,
                teacher_answer="$96",
                teacher_finish="eos",
                teacher_id="example",
            )
            with (
                patch.object(
                    coach,
                    "propose",
                    return_value=("u", dict(first="32", second="2", task="BOTH")),
                ),
                patch.object(
                    coach,
                    "worked",
                    side_effect=[("a", 115), ("b", 155), ("c", 93), ("d", 66)],
                ),
            ):
                self.assertEqual(
                    coach.qualify(item, store, "basic_math")["decision"], "withheld"
                )
            self.assertIsNone(resolve(Q, store))
            self.assertFalse(list(Path(path).glob("*.apm")))
