import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_component_curriculum import connect, study
from moc_concept_explanation import Request
from moc_router_cycle import _journal, _read, drain
from moc_teaching_agenda import BACKGROUND
from moc_teaching_loop import directory, record_trial


class ComponentCurriculumTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ, ANPM_ROUTER_TEACHING="manual",
                                     ANPM_COMPONENT_CURRICULUM="on", ANPM_AUTO_SLEEP="off",
                                     ANPM_TEACHER_ADAPTER="native"))
        self.store = ram_admission_store(Path(tmp.name))
        self.frame = Request("economics", "what")
        self.run = {}

    def admit_source(self):
        return record_trial(self.store, domain="explanation", relation=self.frame.relation,
                            source_id="lesson1", teacher_id="inkling-source1",
                            checks=dict(target=True, control=True),
                            evidence=dict(teacher_provider="Inkling 2 Mini", teacher_adapter="native"))

    def connect(self):
        connect(self.store, self.frame, "lesson1", self.run)
        return self.run["component_curriculum"]["decision"]

    def test_requires_authentic_current_teacher_source(self):
        self.assertEqual(self.connect(), "withheld")
        active = self.admit_source()
        with patch.dict(os.environ, ANPM_TEACHER_ADAPTER="other:backend"):
            self.assertEqual(self.connect(), "withheld")
        file = directory(self.store)/"claims"/active["claim_id"]/(active["evidence_id"] + ".json")
        source = json.loads(file.read_bytes())
        source["evidence"]["teacher_provider"] = "Edited"
        file.write_text(json.dumps(source))
        self.assertEqual(self.connect(), "withheld")
        file.unlink()
        self.assertEqual(self.connect(), "unavailable")
        self.assertFalse(list((_journal(self.store)/"pending").glob("*.json")))

    def test_external_adapter_cannot_substitute_a_different_teacher_during_a_course(self):
        from types import SimpleNamespace
        from moc_connected_teacher import LESSON_TEACHER, complete
        receipt=dict(id="model-answer",model="changed",answer="x",finish_reason="stop",prompt_rows=1,decode_rows=1)
        with patch.dict(os.environ,ANPM_TEACHER_ADAPTER="module:answer"), patch(
                "moc_connected_teacher.import_module",return_value=SimpleNamespace(answer=lambda **kwargs:receipt)):
            token=LESSON_TEACHER.set(("module:answer","expected"))
            try:
                with self.assertRaisesRegex(ValueError,"teacher changed"):
                    complete([],max_tokens=4)
                receipt["model"]="expected"
                self.assertEqual(complete([],max_tokens=4)["teacher_provider"],"expected")
            finally:
                LESSON_TEACHER.reset(token)

    def test_registered_definition_only_and_opt_out(self):
        self.admit_source()
        for frame in (Request("economics", "why"), Request("geometry", "what"),
                      Request("economics", "what", "comparison")):
            connect(self.store, frame, "lesson1", self.run)
        with patch.dict(os.environ, ANPM_COMPONENT_CURRICULUM="off"):
            connect(self.store, self.frame, "lesson1", self.run)
        token = BACKGROUND.set(True)
        try:
            connect(self.store, self.frame, "lesson1", self.run)
        finally:
            BACKGROUND.reset(token)
        self.assertNotIn("component_curriculum", self.run)

    def test_worker_pause_deduplication_and_restart(self):
        self.admit_source()
        self.assertEqual(self.connect(), "queued")
        reopened = ram_admission_store(self.store.path)
        connect(reopened, self.frame, "lesson1", self.run)
        self.assertEqual(self.run["component_curriculum"]["decision"], "duplicate")
        pending = list((_journal(reopened)/"pending").glob("*.json"))
        self.assertEqual(len(pending), 1)
        item = _read(pending[0])
        self.assertEqual(item["teacher_id"], "inkling-source1")
        with patch.dict(os.environ, ANPM_COMPONENT_CURRICULUM="off"):
            with patch("moc_router_cycle._watched_call", side_effect=AssertionError):
                self.assertEqual(drain(reopened,check=lambda: None)["decision"], "idle")
        with patch("moc_router_cycle._watched_call", side_effect=RuntimeError("backend offline")):
            self.assertEqual(drain(reopened,check=lambda: None)["decision"], "retry")
        self.assertEqual(_read(pending[0])["attempts"], 1)
        # Simulate a source whose definition bytes can no longer be loaded.
        with patch("moc_client.ask_moc", side_effect=AssertionError):
            self.assertEqual(study(str(self.store.path), item)["decision"], "withheld")
            altered = {**item, "prompt": "Other course"}
            self.assertEqual(study(str(self.store.path), altered)["decision"], "withheld")
        valid_result = dict(rules=[], decision="verified", targets=[{"source_id": "stored2"}])
        with patch("moc_router_cycle._watched_call", return_value=valid_result):
            self.assertEqual(drain(reopened,check=lambda: None)["completed"], 1)
        self.assertFalse(pending[0].exists())
        self.assertEqual(self.connect(), "duplicate")
