"""Compile authored, unrelated visible lessons without a topic registry or a network service."""

from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_explanation_lesson as lesson

PROMPT = "Explain why the green lamp looks bright and why the amber lamp looks dim. Describe the current in both circuits."
ANSWER = (
    "The green lamp has a closed switch, so current flows freely through its circuit. "
    "This current heats the filament, so the green lamp looks bright.\n\n"
    "The amber lamp has a resistor, so less current flows through its circuit. "
    "The amber filament cools, so the amber lamp looks dim.\n\n"
    "In short, the green lamp draws more current and the amber lamp draws less current. "
    "Loose contacts can make the amber lamp even dimmer."
)
OTHER_QUESTION = "Explain how a drum changes sound when its head tightens."
OTHER_ANSWER = (
    "The head vibrates faster because tension rises. The faster vibration moves air quickly, "
    "so the drum makes a higher sound."
)


def observe(prompt, answer):
    return dict(
        route="inkling",
        finish_reason="eos",
        id="mock-visible",
        prompt=prompt,
        answer=answer,
    )


def catalog_entry(graph):
    e = graph["evidence"]
    return dict(topic=e["topic"], routing=e["routing"], edges=graph["edges"])


class AutomaticLessons(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        no_lexicon = patch.dict(os.environ, ANPM_EXPLANATION_WORDNET=root.name)
        no_lexicon.start()
        self.addCleanup(no_lexicon.stop)
        self.first = lesson.compile_answer(PROMPT, observe(PROMPT, ANSWER))
        self.second = lesson.compile_answer(
            OTHER_QUESTION, observe(OTHER_QUESTION, OTHER_ANSWER)
        )
        self.catalog = list(map(catalog_entry, (self.first, self.second)))

    def test_compiles_new_domains_from_spans_and_observed_connectives(self):
        self.assertNotEqual(self.catalog[0]["topic"], self.catalog[1]["topic"])
        for graph, source in ((self.first, ANSWER), (self.second, OTHER_ANSWER)):
            evidence = graph["evidence"]
            for n, (start, end) in evidence["source_spans"].items():
                self.assertEqual(
                    graph["clauses"][n].rstrip(".").casefold(),
                    source[start:end].rstrip(".").casefold(),
                )
            self.assertEqual(evidence["teacher_answer"], source)
            self.assertEqual(evidence["lexical_source"], "absent")
            self.assertTrue(any(kind == 2 for _, _, kind in graph["edges"]))
            for a, b, k in graph["edges"]:
                self.assertIn(a, graph["clauses"])
                self.assertIn(b, graph["clauses"])
        cause = next(
            n
            for n, c in self.second["clauses"].items()
            if c.startswith("Tension rises")
        )
        effect = next(
            n
            for n, c in self.second["clauses"].items()
            if c.startswith("The head vibrates")
        )
        self.assertIn((cause, effect, 2), self.second["edges"])
        self.assertTrue(lesson.bind(OTHER_QUESTION, self.catalog))

    def test_does_not_detach_noun_complements(self):
        text = "The drum changes pitch because of its membrane tension. The head tightens, so its vibration speeds up."
        graph = lesson.compile_answer(OTHER_QUESTION, observe(OTHER_QUESTION, text))
        self.assertIn(
            "The drum changes pitch because of its membrane tension.",
            graph["clauses"].values(),
        )
        self.assertFalse(
            any(clause.startswith("Of ") for clause in graph["clauses"].values())
        )

    def test_reconstructs_generic_markdown_and_discourse_across_sentences(self):
        question = "Explain the green and amber lamps. End with a brief comparison."
        answer = (
            "- **Green:** The filament draws more current. That’s why the green lamp looks brighter.\n"
            "- **Amber:** The filament draws less current.\n\n**Brief comparison:** Both lamps use the same voltage."
        )
        graph = lesson.compile_answer(question, observe(question, answer))
        self.assertTrue(any(k == 2 for a, b, k in graph["edges"]))
        self.assertEqual(
            [
                (g["paragraph"], g["role"])
                for g in graph["evidence"]["routing"]["groups"]
            ],
            [(1, "explanation"), (1, "explanation"), (2, "summary")],
        )

    def test_reroutes_unseen_wording_to_an_existing_subgraph(self):
        full = lesson.bind(PROMPT, self.catalog)
        self.assertEqual(len(full["groups"]), 3)
        groups = self.first["evidence"]["routing"]["groups"]
        green = lesson.bind("Why does the green lamp look bright?", self.catalog)
        self.assertEqual(list(green["roots"]), groups[0]["nodes"])
        summary = lesson.bind(
            "Briefly compare the green lamp and amber lamp.", self.catalog
        )
        self.assertEqual(list(summary["roots"]), groups[2]["nodes"])
        modifier = lesson.bind(
            "Can loose contacts make the amber lamp dimmer?", self.catalog
        )
        self.assertEqual(list(modifier["roots"]), groups[3]["nodes"])
        self.assertNotEqual(green["roots"], summary["roots"])
        self.assertTrue(
            any(k == 3 and b in summary["roots"] for _, b, k in self.first["edges"])
        )

    def test_rejects_changed_subject_polarity_format_and_unresolved_clauses(self):
        for q in [
            "Why does the green lamp look dim?",
            "Why is it bright?",
            "Why is the green lamp not bright?",
            "Why does the green lamp look bright on Mars?",
            "Why does the green lamp look bright? What does a melon weigh?",
            PROMPT + " Why does the green lamp look dim?",
            "Translate why the green lamp looks bright into Italian.",
        ]:
            with self.subTest(q=q):
                self.assertIsNone(lesson.bind(q, self.catalog))
        self.assertIsNone(lesson.bind(PROMPT, []))
        self.assertIsNone(lesson.bind(PROMPT, [self.catalog[0], self.catalog[0]]))

    def test_withholds_incomplete_compound_teaching(self):
        subject = "Explain why the lamp looks bright."
        for extra in (
            "Tell me the closing time in Osaka today.",
            "Email me the report.",
            "What is the weight of the cabinet?",
            "Tell me why the drum makes sound.",
        ):
            compound = subject + " " + extra
            with self.subTest(extra=extra):
                self.assertIsNone(
                    lesson.compile_answer(compound, observe(compound, ANSWER))
                )
        caveat = ANSWER + " I can’t give the requested reading from that description."
        self.assertIsNone(lesson.compile_answer(PROMPT, observe(PROMPT, caveat)))

    def test_partial_teacher_or_unobserved_relationship_cannot_create_lesson(self):
        ordinary = observe(PROMPT, ANSWER)
        for edits in (
            dict(route="moc"),
            dict(finish_reason="limit"),
            dict(id=""),
            dict(prompt="Elsewhere"),
            dict(
                answer="The green lamp is on the left. The amber lamp is next to the table."
            ),
        ):
            self.assertIsNone(lesson.compile_answer(PROMPT, dict(ordinary, **edits)))
        no_summary = lesson.compile_answer(
            PROMPT, observe(PROMPT, ANSWER.split("\n\nIn short")[0])
        )
        self.assertIsNone(
            lesson.bind(
                "Briefly compare the green lamp and amber lamp.",
                [catalog_entry(no_summary)],
            )
        )
