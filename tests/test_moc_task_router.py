"""Invariants of the task observer shipped alongside the admission gate."""

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_task_router import FACETS, MODEL_PATH, describe_task, features


class TaskObserverTests(unittest.TestCase):
    def test_compound_observation_has_two_independent_heads(self):
        task = describe_task("Explain why a spinning wheel slows down, then calculate the total of 12 and 18.")
        self.assertEqual(set(task["facets"]), {"compute", "explain"})
        self.assertFalse(task["abstained"])
        self.assertEqual(tuple(task["scores"]), FACETS)
        self.assertEqual(set(task["facets"]), set(task["evidence"]))
        self.assertEqual(task["model_sha256"], hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest())
        self.assertFalse({"accepted", "program", "answer"}.intersection(task))

    def test_unknown_words_are_explicit_abstentions(self):
        for text in ("", "zzzyx xxxqqq"):
            with self.subTest(text=text):
                obs = describe_task(text)
                self.assertTrue(obs["abstained"])
                self.assertEqual(obs["facets"], [])
                self.assertTrue(all(value < obs["threshold"] for value in obs["scores"].values()))

    def test_teaching_prompts_and_evaluation_families_are_disjoint(self):
        data = json.loads((ROOT / "benchmarks/moc-task-facets-v1.json").read_text())
        fresh = json.loads((ROOT / "benchmarks/moc-task-compounds-v1.json").read_text())["fresh"]
        train, test = data["train"], data["test"]
        for col in ("prompt", "family"):
            sets = [{r[col].casefold() for r in rows} for rows in (train, test, fresh)]
            for i, s in enumerate(sets):
                for other in sets[i+1:]:
                    self.assertTrue(s.isdisjoint(other))
        train_features = {frozenset(features(r["prompt"])) for r in train}
        self.assertTrue(train_features.isdisjoint(frozenset(features(r["prompt"])) for r in test+fresh))
        self.assertTrue(all(len(r["labels"]) < 2 for r in train))
        self.assertTrue(any(len(r["labels"]) > 1 for r in test))

    def test_scoped_quote_does_not_activate_inner_tasks(self):
        text = "Copy the words 'subtract a deposit, and explain your method'. Then write a script for disk usage."
        result = describe_task(text)
        self.assertEqual(result["facets"], ["create_artifact"])
        self.assertEqual([s["text"] for s in result["spans"]], ["Copy the words", "write a script for disk usage"])

    def test_character_spans_preserve_numeric_arguments_and_per_head_scores(self):
        text = "Convert 3.25 feet to metres and explain your method."
        observation = describe_task(text)
        spans = observation["spans"]
        self.assertEqual([s["text"] for s in spans], ["Convert 3.25 feet to metres", "explain your method"])
        self.assertEqual([s["facets"] for s in spans], [["compute"], ["explain"]])
        for span in spans:
            self.assertEqual(text[span["start"]:span["end"]], span["text"])
        for label in FACETS:
            self.assertEqual(observation["scores"][label], max(s["scores"][label] for s in spans))

    def test_input_limit_is_visible_to_observers(self):
        text = " " * 4096 + "Calculate the total."
        result = describe_task(text)
        self.assertTrue(result["truncated"])
        self.assertTrue(result["abstained"])
        self.assertFalse(describe_task("Why are leaves green?")["truncated"])
