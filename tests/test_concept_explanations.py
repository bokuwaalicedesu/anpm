import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_concept_explanation import parse
from moc_conversation import InventoryConversation
from moc_teaching_loop import record_trial


class ConceptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = ram_admission_store(self.temp.name)
        self.session = InventoryConversation()
        self.calls = []
        self.block = False
        self.target = "Photosynthesis converts incoming light energy into chemical energy."
        self.environment = patch.dict(os.environ, {"ANPM_ROUTER_TEACHING":"off", "ANPM_FIVE_W":"off"})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def teacher(self, question, *_args, answer_choices=(), **_kwargs):
        self.calls.append(question)
        answer = self.target
        if "NEITHER" in answer_choices:
            answer = "A" if "A: "+self.target in question else "B"
        if "INSUFFICIENT" in answer_choices:
            answer = "SUPPORTED" if self.block else "INSUFFICIENT"
        return dict(id="observation"+str(len(self.calls)), route="inkling", prompt=question,
                    finish_reason="eos", answer=answer, prompt_rows=100, decode_rows=4,
                    teacher_provider="test adapter", teacher_adapter="example",engine_timings={})

    def ask(self, question):
        with patch("moc_client.native_control", side_effect=self.teacher):
            return ask_moc(question, admissions_path=self.store, grounded=True,
                           conversation=self.session, save=False)

    def test_definition_and_unseen_beneficiary_train_separate_claims(self):
        first=self.ask("What is photosynthesis?")
        self.assertEqual(first["admission"]["decision"],"admitted")
        self.target="Photosynthesis benefits organisms that make organic compounds from light."
        second=self.ask("Who benefits from it?")
        self.assertEqual(second["admission"]["decision"],"admitted")
        self.assertEqual(first["concept_explanation"]["root_id"],second["concept_explanation"]["root_id"])
        self.assertNotEqual(first["concept_explanation"]["graph_id"],second["concept_explanation"]["graph_id"])
        self.assertEqual(len(self.calls),6)
        self.session=InventoryConversation()
        both=self.ask("Define photosynthesis, and who benefits from it?")
        self.assertEqual(both["route"],"moc")
        self.assertEqual(both["concept_explanation"]["facets"],["what","who"])
        self.assertEqual(len(both["concept_explanation"]["links"]),2)
        self.assertEqual(both["prompt_rows"]+both["decode_rows"],0)
        self.assertEqual(len(self.calls),6)
        self.assertIn(self.target,both["answer"])

    def test_withholding_and_quarantine_prevent_serving(self):
        self.block=True
        rejected=self.ask("What is photosynthesis?")
        self.assertEqual(rejected["admission"]["decision"],"rejected")
        self.block=False
        reply=self.ask("What is photosynthesis?")
        self.assertEqual(reply["admission"]["decision"],"admitted")
        trace=reply["concept_explanation"]
        record_trial(self.store,domain="explanation",relation=parse("What is photosynthesis?").relation,
                     source_id=trace["source_id"],teacher_id=trace["teacher_id"],checks={"target":False,"control":True})
        again=self.ask("Define photosynthesis")
        self.assertEqual(again["route"],"inkling")

    def test_definition_prerequisite_for_an_implicit_teacher_subject(self):
        self.target="An easel is a stand for displaying paintings."
        definition=self.ask("What does easel mean?")
        self.target="Artists use stands to display their paintings in galleries."
        result=self.ask("Who benefits from an easel?")
        self.assertEqual(result["admission"]["decision"],"admitted")
        original_calls=len(self.calls)
        self.assertEqual(self.ask("Who gains from it?")["route"],"moc")
        self.assertEqual(len(self.calls),original_calls)
        graph=definition["concept_explanation"]
        record_trial(self.store,domain="explanation",relation=parse("Define easel").relation,
                     source_id=graph["source_id"],teacher_id=graph["teacher_id"],
                     checks={"target":False,"control":True})
        self.assertEqual(self.ask("Who benefits from an easel?")["route"],"inkling")

    def test_boundaries_for_scope_and_referent(self):
        self.assertIsNone(parse("Where is RAM found?"))
        basic=parse("Who benefits most from scaffolding?")
        extra=parse("Who gets the greatest benefit from having more scaffolding?")
        self.assertEqual(basic.root_id,extra.root_id)
        self.assertNotEqual(basic.graph_id,extra.graph_id)
        physical=parse("Where in a tower is scaffolding usually installed?")
        self.assertEqual(physical.subject,"scaffolding")
        self.assertNotEqual(physical.graph_id,parse("Where is scaffolding used?").graph_id)
        self.assertNotEqual(physical.graph_id,parse("Where is scaffolding located in a barn?").graph_id)
        self.assertNotEqual(parse("What is RAM?").root_id,parse("What is a ram?").root_id)
        self.assertNotEqual(parse("What is RAM?").root_id,parse("What is ram?").root_id)
        self.assertIsNone(parse("Who benefits most from more fish or whales?"))
        unclear=self.ask("Why is it like that?")
        self.assertIn("subject",unclear["answer"].lower())
        self.assertFalse(self.calls)

if __name__=="__main__":
    unittest.main()
