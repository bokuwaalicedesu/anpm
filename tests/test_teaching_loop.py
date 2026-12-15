import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moc_router_cycle import _journal, drain
from moc_teaching_agenda import enqueue, enqueue_inquiry, study_inquiry
from moc_teaching_loop import claim_status, freeze_challenge, record_trial


class TeachingTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.enterContext(patch.dict(os.environ, ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off"))
        self.good = {"target":True, "control":True}

    def record(self, source, checks, **kw):
        return record_trial(self.path, domain="scene", relation="exterior paint", source_id=source,
                            teacher_id="real-request-"+source, checks=checks, **kw)

    def freeze(self, source, prediction):
        return freeze_challenge(self.path, domain="scene", relation="exterior paint",
                                source_id=source, prediction=prediction)

    def status(self, source):
        return claim_status(self.path,"scene","exterior paint",source)

    def test_independent_prediction_compares_both_checks_and_source(self):
        target = {"mesh":8}
        with self.assertRaises(ValueError):
            self.freeze("first",target)
        self.assertEqual(self.record("first",self.good)["scope"],"local")
        with self.assertRaises(ValueError):
            self.freeze("first",target)
        challenge = self.freeze("second",target)
        self.assertEqual(challenge, self.freeze("second",target))
        with self.assertRaises(ValueError):
            self.freeze("second",{"mesh":7})
        with self.assertRaises(ValueError):
            self.record("second", self.good, challenge=challenge,evidence={"prediction":{"mesh":5}})
        self.assertFalse(self.status("second")["active"])
        accepted=dict(challenge=challenge,evidence={"prediction":target})
        self.assertEqual(self.record("second", self.good, **accepted)["scope"],"promoted")
        self.assertEqual(self.record("second", self.good, **accepted)["local_count"],2)
        self.assertFalse(self.status("unseen third house")["active"])
        third=self.freeze("third",target)
        negative = self.record("third",{"target":True,"control":False},challenge=third,evidence={"prediction":target})
        self.assertEqual(negative["scope"],"quarantined")
        self.assertFalse(negative["active"])
        self.assertEqual(self.status("first")["scope"],"local")
        self.assertEqual(self.status("second")["local_count"],2)

    def test_incomplete_evidence_or_corrupt_index_cannot_authorize(self):
        for bad in ({},{"target":True},{"target":True,"control":1}):
            with self.assertRaises(ValueError):
                self.record("one",bad)
        self.record("one",self.good)
        index,=self.path.rglob("index.bin")
        payload=index.read_bytes()
        index.write_bytes(payload[:-1]+bytes([payload[-1]^1]))
        with self.assertRaises(ValueError):
            self.status("one")

    def test_five_w_questions_do_not_multiply_when_the_next_turn_arrives(self):
        first = enqueue(self.path,"Memory","what",root_id="memory",teacher_id="1")
        self.assertEqual(first["queued"],4)
        again = enqueue(self.path,"Memory","what",root_id="memory",teacher_id="2")
        self.assertEqual(again["queued"],0)
        self.assertEqual(len(list((_journal(self.path)/"pending").glob("*.json"))),4)
        with patch.dict(os.environ,ANPM_FIVE_W="off"):
            self.assertEqual(enqueue(self.path,"Bridge","what",root_id="bridge",teacher_id="3")["decision"],"disabled")

    def test_unknown_domain_inquiry_cannot_publish_rules(self):
        item=dict(kind="request",prompt="Which of the two parts do you mean?",
                  teacher_id="1",teacher_answer="Please specify the part.")
        unresolved=dict(decision="withheld", teaching_issue="ambiguous or compound request")
        enqueue_inquiry(self.path,item,unresolved)
        row=json.loads(next((_journal(self.path)/"pending").glob("*.json")).read_bytes())
        observed=dict(id="abc",route="inkling",prompt_rows=25,decode_rows=18,finish_reason="eos",
                      answer=json.dumps(dict(what="choose part", who="user", where="assembly",when="UNKNOWN",why="unknown target")))
        with patch("path_native_client.ask",return_value=observed):
            fit=study_inquiry(row)
        self.assertEqual(fit["decision"],"proposed")
        self.assertEqual(fit["rules"],[])
        self.assertEqual(fit["facet_positions"],43)
        with patch("moc_router_cycle._watched_call",return_value=fit):
            batch=drain(self.path,check=lambda:None)
        self.assertFalse(batch["published"])
        self.assertEqual(batch["items"][0]["five_w"]["where"],"assembly")

    def test_active_foreground_defers_curriculum_but_keeps_the_job(self):
        enqueue(self.path,"Memory","what",root_id="memory",teacher_id="1")
        with patch("moc_auto_sleep._foreground",return_value=(True,0)), \
             patch("moc_router_cycle._watched_call",side_effect=AssertionError):
            self.assertEqual(drain(self.path,force=False,check=lambda:None)["completed"],0)
        self.assertEqual(len(list((_journal(self.path)/"pending").glob("*.json"))),4)

    def test_router_reviews_source_and_distinguishes_a_second_facet(self):
        from moc_concept_explanation import parse
        from moc_teaching_agenda import teach_concept_wording
        frame=parse("What is RAM?")
        item=dict(prompt="What is RAM?", store=str(self.path), concept=dict(
            graph_id=frame.graph_id, source_id="source", claim_id="verified"))
        status=dict(claim_id="verified",scope="local")
        with patch("moc_concept_explanation._stored", return_value=({},status,"source")):
            answers=iter(["DEFINITION","BENEFICIARY"])
            result=teach_concept_wording(item,lambda *_:next(answers))
            self.assertEqual(result["decision"],"verified")
            self.assertEqual(result["rules"][0]["use"],"nomination")
            self.assertEqual(teach_concept_wording(item,lambda *_:"DEFINITION")["rules"],[])
            item["concept"]["source_id"]="other"
            self.assertIsNone(teach_concept_wording(item,lambda *_:self.fail("unexpected teacher call")))

    def test_how_nomination_distinguishes_mechanism_from_cause_on_archived_wording(self):
        from moc_concept_explanation import parse
        from moc_teaching_agenda import teach_concept_wording
        q="how does the internet works"
        frame=parse(q)
        item=dict(prompt=q,store=str(self.path),concept=dict(graph_id=frame.graph_id,source_id="source",claim_id="test"))
        status=dict(claim_id="test",scope="local")
        with patch("moc_concept_explanation._stored",return_value=({},status,"source")):
            choices=iter(("MECHANISM","CAUSE"))
            result=teach_concept_wording(item,lambda q,labels:next(choices))
            self.assertEqual((result["decision"],result["facet"]),("verified","how"))
            self.assertEqual(teach_concept_wording(item,lambda q,labels:"CAUSE")["decision"],"withheld")
