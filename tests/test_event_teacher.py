import unittest
from unittest.mock import Mock, patch

from moc_event_scope import parse_training
import moc_event_teacher as teacher


class TeacherQualification(unittest.TestCase):
    def test_ambiguous_proposals_withheld(self):
        options = {
            1: ["Ranked first", "was placed"],
            2: ["ranked second", "was placed"],
        }
        self.assertEqual(
            teacher.nominations(options), {"ranked first": 1, "ranked second": 2}
        )

    def test_unsuitable_source_never_contacts_teacher(self):
        store = Mock()
        store.lookup_execution.return_value = None
        item = dict(
            prompt="Who won? Iris came first.",
            teacher_finish="eos",
            teacher_id="123",
            teacher_answer="Iris.",
        )
        with patch.object(teacher, "propose", side_effect=AssertionError):
            self.assertIsNone(teacher.qualify(item, store, "guess"))
            item.update(
                image_present=True,
                prompt="Who won? Iris came first and Will came second.",
            )
            self.assertIsNone(teacher.qualify(item, store, "guess"))

    def test_one_disagreement_withholds_the_form(self):
        with patch.object(
            teacher,
            "classify",
            return_value=(
                {"forward": "Lena", "backward": "Omar", "control": "INSUFFICIENT"},
                ["receipt"],
            ),
        ):
            keep, ids = teacher.reading_trials(
                None,
                "test",
                [
                    ("forward", "surface", "Lena"),
                    ("backward", "surface", "Lena"),
                    ("control", "boundary", "INSUFFICIENT"),
                ],
            )
        self.assertEqual(keep, {"boundary"})
        self.assertEqual(ids, ["receipt"])

    def test_source_name_swap_changes_evidence(self):
        left = teacher.line("Lena", "Omar", "ended top", "ended next", "at the finish")
        right = teacher.line(
            "Lena", "Omar", "ended top", "ended next", "at the finish", True
        )
        self.assertEqual(left, "At the finish, Lena ended top and Omar ended next.")
        self.assertEqual(right, "At the finish, Omar ended next and Lena ended top.")

    def test_independent_ordinal_required_for_source(self):
        source = parse_training(
            "Who finished first? Ada finished first and Will ended second."
        )
        p1, p2 = [r["predicate"] for r in source["clauses"]]

        def wrong(folder, label, policy, queries, options, size=4):
            return {q: "ONE" for q in queries}, []

        with patch.object(teacher, "classify", side_effect=wrong):
            with self.assertRaisesRegex(ValueError, "independently"):
                teacher.verify_ordinals(None, {p1: 1, p2: 2}, {1: p1, 2: p2})

    def test_negative_grading_is_literal(self):
        self.assertEqual(
            teacher.clean(" Came in SECOND-place. "), "came in second-place"
        )
        self.assertEqual(teacher.clean("came first; and she also won"), "")


class ContrastiveWording(unittest.TestCase):
    def test_ordinal_changes_preserve_word_order(self):
        from moc_event_paraphrases import new_predicates

        plan = dict(
            one="Who ranked first in the race?",
            two="Who ranked second in the race?",
            topic="ordering",
        )
        with patch(
            "moc_event_paraphrases.call", return_value=("receipt", {"0": "placed"})
        ):
            result = new_predicates(None, plan, {"finished first": 1, "came second": 2})
        self.assertEqual(
            result,
            {
                "finished first": 1,
                "came second": 2,
                "finished second": 2,
                "came first": 1,
                "placed first": 1,
                "placed second": 2,
            },
        )

    def test_counterexample_disqualifies_both_orders(self):
        from moc_event_paraphrases import rank_entailment

        plan = dict(one="Who ranked first?", two="Who ranked second?")
        predicates = {
            "finished first": 1,
            "finished second": 2,
            "scored first": 1,
            "scored second": 2,
        }

        def judge(folder, label, policy, questions, choices, size):
            return (
                {
                    q: ("COMPATIBLE" if "scored first" in q else "CONTRADICTION")
                    for q in questions
                },
                ["r"],
            )

        with patch("moc_event_paraphrases.classify", side_effect=judge):
            clean, ids = rank_entailment(None, plan, predicates)
        self.assertEqual(clean, {"finished first": 1, "finished second": 2})
        self.assertEqual(ids, ["r"])

    def test_article_bearing_query_survives_rejected_articleless_marker(self):
        import json
        import tempfile
        from pathlib import Path
        from moc_event_paraphrases import short_stages

        model = dict(
            topic="standing",
            pred={"placed first": 1, "placed second": 2},
            q={"who won the race": [1, "event"], "who won eventide": [1, "final"]},
            scopes={
                "in the race": "event",
                "at the qualifying stage": "qualifying",
                "at the decisive stage": "final",
            },
            joins=[],
        )
        source = {"question": "who won the race"}

        def read(folder, key, system, data, schema):
            if key.startswith("direct-"):
                second = "Ravi" in data["passage"]
                return key, {
                    "qualifying": "Mina" if second else "UNKNOWN",
                    "final": "Ravi" if second else "Nora",
                    "form": "IDIOMATIC"
                    if data["modifier"] == "in the eventide"
                    else "MALFORMED",
                }
            if key.startswith("question-"):
                return key, {"person": "Ravi" if "Ravi" in data else "Nora"}
            self.fail(key)

        def categorise(folder, label, pol, requests, options, size):
            return {
                r: options[1] if label == "selection-format" else options[0]
                for r in requests
            }, []

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("moc_event_paraphrases.call", side_effect=read),
            patch("moc_event_paraphrases.classify", side_effect=categorise),
        ):
            folder = Path(folder)
            (folder / "round-names-0.json").write_text(
                json.dumps(
                    {
                        "user": json.dumps(
                            {"0": "in the eventide", "1": "in eventide"}
                        ),
                        "native": {
                            "answer": json.dumps({"0": "DECISIVE", "1": "DECISIVE"})
                        },
                    }
                )
            )
            result, checks = short_stages(
                folder, model, source, {}, {1: "placed first", 2: "placed second"}
            )
        self.assertIn("who won the eventide", result["q"])
        self.assertNotIn("who won eventide", result["q"])
        self.assertEqual(checks["withheld"], ["in eventide"])
