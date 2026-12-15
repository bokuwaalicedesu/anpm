import itertools
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_router_cycle import _native, _nomination


class ConnectedTeacherTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = RamAdmissions(Path(self.directory.name) / "store")
        self.calls = []
        self.answers = iter(())
        module = ModuleType("anpm_test_provider")
        module.answer = self.answer
        self.enterContext(patch.dict(sys.modules, {module.__name__: module}))
        self.enterContext(patch.dict("os.environ", ANPM_TEACHER_ADAPTER="anpm_test_provider:answer",
                                    ANPM_ROUTER_TEACHING="manual", ANPM_SLEEP_GENERATIONS="off"))
        self.enterContext(patch("moc_client.ask", side_effect=AssertionError("Unexpected native model call")))
        self.sequence = itertools.count()

    def answer(self, *, messages, max_tokens, choices, grammar):
        self.calls.append((messages, choices))
        return dict(id=str(next(self.sequence)), answer=next(self.answers), finish_reason="stop",
                    model="controlled-model", prompt_rows=18, decode_rows=3)

    def test_foreground_qualification_and_worker_share_configured_teacher(self):
        self.answers = iter(("5", "OUT", "24", "36,34", "21", "inventory_count"))
        prompt = "I have 8 apples and deliver 3 to a colleague."
        run = ask_moc(prompt, admissions_path=self.store, save=False)
        self.assertEqual(run["route"], "teacher")
        self.assertEqual(run["teacher_provider"], "controlled-model")
        self.assertEqual(self.calls[0][0][-1]["content"], prompt)
        self.assertEqual(run["qualification"]["teacher_calls"], 4)
        self.assertEqual(run["admission"]["decision"], "admitted")
        self.assertEqual(run["native"]["provider_finish_reason"], "stop")
        self.assertEqual(run["router_feedback"]["decision"], "queued")
        self.assertEqual(len(self.calls), 5)
        new = ask_moc("I have 36 apples and deliver 11 to Sam.",
                      admissions_path=RamAdmissions(self.store.path), save=False)
        self.assertEqual(new["learned_transfer"]["value"], 25)
        self.assertEqual(new["foreground_teacher_calls"], [])
        nomination = _native("Which family?", ["inventory_count", "unknown"])
        self.assertEqual(nomination["answer"], "inventory_count")
        self.assertEqual(nomination["finish_reason"], "eos")
        self.assertEqual(self.calls[-1][1], ("inventory_count", "unknown"))

    def test_unbound_request_queues_connected_teachers_answer_without_admission(self):
        self.answers = iter(("I need the list of pieces to help with your puzzle.",))
        prompt = "Can we sort the pieces of my star-shaped puzzle?"
        run = ask_moc(prompt, admissions_path=self.store, save=False)
        self.assertEqual(run["route"], "teacher")
        self.assertEqual(run["router_feedback"]["decision"], "queued")
        self.assertEqual(run["teacher_provider"], "controlled-model")
        self.assertEqual(self.calls[0][0][-1]["content"], prompt)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.store.records())

    def test_worker_rejects_changed_model_under_same_adapter(self):
        self.answers = iter(("inventory_count",))
        item = {"id":"lesson", "teacher_provider":"other-model"}
        with self.assertRaisesRegex(ValueError, "model changed"):
            _nomination(Path(self.directory.name), item, "Which family?", ["inventory_count"],
                        _native, lambda: None, [])
        self.assertFalse(any(Path(self.directory.name).rglob("*.json")))

    def test_incomplete_or_out_of_vocabulary_choices_cannot_nominate(self):
        self.answers = iter(("maybe",))
        with self.assertRaisesRegex(ValueError, "outside"):
            _native("Which family?", ["inventory_count", "unknown"])
