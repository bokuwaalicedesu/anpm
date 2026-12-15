import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_boundary_curriculum import _contract, _examples, connect, study
from moc_concept_explanation import Request
from moc_teaching_loop import record_trial
from moc_router_cycle import _journal, _read


class BoundaryCurriculumTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ,ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off"))
        self.store=ram_admission_store(Path(tmp.name))
        self.frame=Request("RAM","who")
        self.trace=dict(route="moc",answer="Source passage.",concept_explanation={"links":[],"claim_id":"claim"})

    def test_fresh_contradictory_cases_share_a_resource_and_change_demand_pressure(self):
        for subject in ("RAM","seats"):
            both=_examples(subject)
            self.assertEqual([s.rank for _,s in both],[-1,1])
            self.assertEqual(both[0][1].contract,both[1][1].contract)
        self.assertFalse(_examples("medicines"))

    def test_queue_reuses_source_proof_and_withholds_after_source_removed(self):
        record_trial(self.store,domain="explanation",relation=self.frame.relation,source_id="receipt-1",
                     teacher_id="answer-123",checks=dict(target=True,control=True),
                     evidence=dict(teacher_provider="Inkling 2 Mini"))
        for _ in range(2):
            connect(self.store,self.frame,"receipt-1",self.trace,lambda *args:None)
        pending=list((_journal(self.store)/"pending").glob("*.json"))
        self.assertEqual(len(pending),1)
        item=_read(pending[0])
        self.assertEqual(item["teacher_id"],"answer-123")
        with patch("moc_router_cycle._native",side_effect=AssertionError):
            decision=study(str(self.store.path),item)
        self.assertEqual(decision["decision"],"withheld")

    def test_an_unrelated_target_cannot_augment_a_verified_subject(self):
        self.store.admit(_contract(self.frame,"src"),["compare_examples","other-resource"],{"teacher_request_id":"test"})
        connect(self.store,self.frame,"src",self.trace,lambda *_:self.fail("unexpected activation"))
        self.assertEqual(self.trace["answer"],"Source passage.")
