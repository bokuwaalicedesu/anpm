"""The shape matcher alone never authorizes a numeric answer."""

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch
import moc_interval_induction as m
from moc_ram import RamAdmissions

SOURCE = "Lena used 20 minutes and then 20 minutes from a 60-minute break. How long was left?"
ANSWER = "Lena had 20 minutes left. (60 - 20 - 20 = 20)"


def resolve(q, store):
    out = {}

    def stage(*a, **kw):
        pass

    return out if m.handle(q, store, out, stage, stage) else None


class Intervals(unittest.TestCase):
    def test_repeated_operands_lift_without_reordering_whole(self):
        code, order, value = m.literal(ANSWER, SOURCE)
        self.assertEqual((order[0], value), (2, 20))
        for a, b, total in ((6, 7, 13), (9, 30, 40), (13, 12, 80)):
            q = m.substitute(SOURCE, (a, b, total))
            self.assertEqual(m.apply(code, order, m.frame(q)[1]), total - b - a)
        self.assertEqual(
            m.literal("20 minutes (60 - (20 + 20) = 20)", SOURCE)[1:], (order, value)
        )

    def test_source_shape_and_bad_evidence(self):
        for answer in (
            "60 - 20 - 20 = 20",
            "20 minutes",
            "20 seconds (60 - 20 - 20 = 20)",
            "20 minutes (60 - 20 - 20 = 21)",
            ANSWER + " 40 minutes",
            ANSWER * 2,
            "20 minutes (3 / 60 - 20 - 20 = 20)",
        ):
            self.assertIsNone(m.literal(answer, SOURCE))
        for q in (
            SOURCE.replace("20", "-20", 1),
            SOURCE.replace("minutes", "days", 1),
            SOURCE.replace("20", "20.0", 1),
            SOURCE + " Why?",
            SOURCE.replace("20", "020", 1),
        ):
            self.assertIsNone(m.frame(q))
        for malformed in (
            b"",
            bytes([0, 1, 32, 2, 32]),
            bytes([0, 1, 33, 1, 33]),
            bytes([0, 1, 33, 2, 35]),
        ):
            self.assertFalse(m.supported_code(malformed))

    def test_ordinary_qualifier_boundaries_and_restart(self):
        with TemporaryDirectory() as d:
            store = RamAdmissions(Path(d))
            self.assertIsNone(resolve(SOURCE, store))
            item = dict(
                prompt=SOURCE,
                teacher_id="example",
                teacher_answer=ANSWER,
                teacher_finish="eos",
            )
            # Synthetic successes here only test the persistence and binding mechanics.
            with (
                patch.object(m, "verify", return_value={}),
                patch.object(m, "_variants", return_value=("author", {})),
            ):
                self.assertEqual(
                    m.qualify(item, store, "unclear")["decision"], "admitted"
                )
            opened = RamAdmissions(Path(d))
            actual = resolve(m.substitute(SOURCE, (12, 21, 34)), opened)
            self.assertEqual(
                (actual["answer"], actual["prompt_rows"], actual["decode_rows"]),
                ("1 minute", 0, 0),
            )
            for q in (
                SOURCE.replace("then", "simultaneously"),
                SOURCE.replace("Lena", "Elena"),
                SOURCE.replace("left", "used"),
                SOURCE.replace("20", "41", 1),
            ):
                self.assertIsNone(resolve(q, opened))
            self.assertEqual(len(list((Path(d) / "context-links").glob("*.acl"))), 1)

    def test_rejected_secondary_evidence_cannot_write(self):
        with TemporaryDirectory() as d:
            store = RamAdmissions(Path(d))
            item = dict(
                prompt=SOURCE,
                teacher_id="example",
                teacher_answer=ANSWER,
                teacher_finish="eos",
            )
            with patch.object(m, "verify", side_effect=ValueError("conflicting goal")):
                self.assertEqual(
                    m.qualify(item, store, "interval")["decision"], "withheld"
                )
            self.assertIsNone(resolve(SOURCE, store))
            self.assertFalse(list(Path(d).glob("*.apm")))

    def test_qualified_ellipsis_links_prior_graph_only(self):
        import moc_interval_binding as b

        q = "During 62 minutes Rob ran for 15 minutes and later another 21 more. How long was left?"
        item = dict(
            prompt=q,
            teacher_id="seen",
            teacher_answer="26 minutes.",
            teacher_finish="eos",
        )
        with TemporaryDirectory() as d:
            store = RamAdmissions(Path(d))
            self.assertIsNone(m.qualify(item, store, "nomination"))
            self.assertIsNone(resolve(q, store))
            code, order, _ = m.literal(ANSWER, SOURCE)
            store.admit(
                m.GRAPH, [m.VERSION, code.hex()], dict(teacher_request_id="example")
            )
            with patch.object(
                b, "same_unit_proof", side_effect=ValueError("different units")
            ):
                self.assertEqual(
                    m.qualify(item, store, "other")["decision"], "withheld"
                )
            self.assertIsNone(resolve(q, store))
            with (
                patch.object(b, "same_unit_proof", return_value={}),
                patch.object(m, "verify", return_value={}),
            ):
                self.assertEqual(
                    m.qualify(item, store, "other")["decision"], "admitted"
                )
            self.assertEqual(
                resolve(q.replace("21 more", "15 more"), store)["answer"], "32 minutes"
            )
            self.assertIsNone(resolve(q.replace("62 minutes", "36 minutes"), store))
            self.assertIsNone(resolve(q.replace("more", "seconds"), store))
            self.assertIsNone(resolve(q.replace("later", "simultaneously"), store))
            self.assertIsNone(resolve(q.replace("15 minutes", "15 more"), store))

    def test_worked_markers_must_agree_even_if_concatenated(self):
        from moc_connected_teacher import teacher_configuration

        base = dict(
            id="test-probe",
            finish_reason="eos",
            teacher_identity=teacher_configuration(),
            prompt_rows=4,
            decode_rows=3,
        )
        with TemporaryDirectory() as d, patch("moc_ram_guard.require_headroom"):
            for i, (answer, accept) in enumerate(
                (
                    ("RESULT = 13RESULT = 13", True),
                    ("RESULT = 31RESULT = 13", False),
                    ("RESULT = 13\nRESULT = 8", False),
                )
            ):
                with patch(
                    "moc_connected_teacher.request_teacher",
                    return_value={**base, "answer": answer},
                ):
                    if accept:
                        self.assertEqual(m.worked(Path(d), str(i), SOURCE)[0], 13)
                    else:
                        with self.assertRaises(ValueError):
                            m.worked(Path(d), str(i), SOURCE)

    def test_explicit_different_unit_vetoes_inherited_read(self):
        import moc_interval_binding as bind

        q = "During 62 minutes Rob ran for 15 minutes and later another 21 more. How long was left?"
        _, slots, forms = bind.shape(q)
        def wrong(*args):
            return "test-probe", dict(unit="minutes", reading="explicit")

        with (
            TemporaryDirectory() as d,
            patch("moc_count_guard_language.call", side_effect=wrong),
        ):
            with self.assertRaises(ValueError):
                bind.same_unit_proof(Path(d), q, slots, forms)


if __name__ == "__main__":
    unittest.main()
