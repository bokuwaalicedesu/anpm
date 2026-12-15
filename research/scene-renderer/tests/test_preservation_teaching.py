"""Replay real connected-teacher ballots and challenge the source, ownership and mode guards."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MODULE))
import generate
import scene_preservation as ps
from scene_revision import _graph,_key
from moc_admission import ram_admission_store
from moc_scene_edit_intent import is_edit_request

STUDY=MODULE.parents[1]/"docs/experiments/2026-12-13-preserved-scene-edits/teaching"
SOURCES=STUDY.parents[1]/"2026-12-13-ring-color-followup/independent/after"
def read(path):
    return json.loads(path.read_text())


class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.store=ram_admission_store(STUDY/"clean-verified/store")
        self.record=read(STUDY/"attempt-3/decision-0.json")
        self.record.update(parent_path=str(SOURCES/"0/parent"),child_path=str(STUDY/"attempt-3/teacher-0"))
        self.graph=self.record["parent_graph"]
        _,self.program=_graph(self.store,self.graph)
        self.patcher=patch.dict("os.environ",ANPM_ROUTER_TEACHING="manual")
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_native_ballots_and_free_suggestions_reproduce_the_rule(self):
        ballots={p["question_sha256"]:p for p in self.record["probes"]}
        def replay(question,choices):
            ballot=ballots[sha256(question.encode()).hexdigest()]
            self.assertEqual(ballot["choices"],choices)
            return ballot["label"]
        result=ps.teach(self.record,self.store,replay)
        self.assertEqual(result["rules"],self.record["rules"])
        self.assertEqual(result["proposed_surfaces"],self.record["proposed_surfaces"])
        self.assertNotEqual(result["parent_graph"],result["independent_graph"])

    def test_full_scene_still_reaches_generation_when_its_second_clause_is_a_paint_directive(self):
        self.assertFalse(is_edit_request("Draw a house. Make the roof blue."))
        self.assertTrue(is_edit_request("Keep the sphere unchanged. Make the ring brown."))

    def test_unverified_wording_can_be_a_hypothesis_but_cannot_execute(self):
        binding=ps.candidate(self.store,self.graph,self.program,"Paint the ring pink. Inspect the sphere.")
        self.assertIsNotNone(binding)
        self.assertIsNone(ps.learned(self.store,binding))
        with tempfile.TemporaryDirectory() as tmp, patch("moc_router_cycle._watched_native", side_effect=AssertionError):
            receipt=generate.run_scene("Paint the ring pink. Inspect the sphere.","anpm-only",Path(tmp)/"trial",
                                       1024,768,store=self.store.path,source_only=True,parent_run=self.record["parent_path"],
                                       conversation_id=self.record["conversation_id"])
        self.assertEqual((receipt["status"],receipt["prompt_positions"]),("deferred",0))

    def test_perturbed_observation_and_ineffective_edit_cannot_promote(self):
        for field in ("child_path","parent_path"):
            r={**self.record,field:"/nonexistent-anpm-study"}
            self.assertEqual(ps.teach(r,self.store,lambda *args:self.fail())["decision"],"withheld")
        wrong=copy.deepcopy(self.record)
        wrong["role_check"]["teacher_id"]=wrong["teacher_id"]
        self.assertEqual(ps.teach(wrong,self.store,lambda *args:self.fail())["decision"],"withheld")
        r=copy.deepcopy(self.record)
        parent=r["parent_scene"]["revision"]
        child=r["child_revision"]
        parent["overrides"]=child["overrides"]
        parent.pop("revision_id")
        parent["revision_id"]=_key(parent)
        child.pop("revision_id")
        child["parent"]=parent["revision_id"]
        child["revision_id"]=_key(child)
        self.assertEqual(ps.teach(r,self.store,lambda *args:self.fail())["decision"],"withheld")

    def test_no_equivalence_between_preservation_and_paint_authorization(self):
        record=self.record
        binding=ps.candidate(self.store,self.graph,self.program,record["prompt"])
        self.assertEqual(binding["target"],"ring")
        self.assertEqual(binding["protected_target"],"sphere")
        self.assertNotEqual(binding["paint"]["material_id"],binding["protected_material_id"])
        self.assertNotEqual(ps.learned(self.store,binding)["key"],binding["paint"]["rule"])
        for directive in ("Paint the sphere cyan. Leave the ring just as it is.",
                          "Paint the ring teal. Leave the ring just as it is.",
                          "Paint the ring gray if the sphere holds still.",
                          "Paint the ring pink. Leave the cone just as it is.",
                          "Paint the ring pink. Leave the sphere just as it is. Move the camera."):
            self.assertIsNone(ps.candidate(self.store,self.graph,self.program,directive))
        with patch("moc_router_cycle.active_model",return_value={"rules":record["rules"],"generation":1}):
            self.assertIsNone(ps.candidate(self.store,self.graph,self.program,record["prompt"]))

    def test_rejected_foreground_teacher_is_counted_and_never_publishes(self):
        other=dict(route="inkling",id="unit-control",prompt_rows=4,decode_rows=2,answer="OTHER",finish_reason="eos")
        with tempfile.TemporaryDirectory() as tmp, patch("moc_router_cycle._watched_native",return_value=other):
            receipt=generate.run_scene("Paint the ring gray. Inspect the sphere.","anpm-enabled",Path(tmp)/"trial",
                                       1024,768,store=self.store.path,source_only=True,parent_run=self.record["parent_path"],
                                       conversation_id=self.record["conversation_id"])
        self.assertEqual(receipt["route"],"ANPM + Inkling deferred")
        self.assertEqual((receipt["prompt_positions"],receipt["decode_positions"]),(4,2))
        self.assertNotIn("router_feedback",receipt)
