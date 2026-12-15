import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MODULE))
import generate
import scene_edit_feedback as study
from moc_admission import ram_admission_store
from moc_scene_edit_intent import is_edit_request
from scene_program import material_meshes
from scene_revision import _graph

EVIDENCE=MODULE.parents[1]/"docs/experiments/2026-12-13-ring-color-followup/teaching"
CHECKPOINT=EVIDENCE/"prospective-rerun/pathways"


class NamedPaintTests(unittest.TestCase):
    def setUp(self):
        self.store=ram_admission_store(CHECKPOINT)
        self.record=json.loads((EVIDENCE/"prospective-rerun/worker.json").read_text())

    def test_measured_teacher_votes_replay_and_resolve_ports_on_distinct_graphs(self):
        votes={r["question_sha256"]: r for r in self.record["probes"]}
        def replay(q,labels):
            r=votes[sha256(q.encode()).hexdigest()]
            self.assertEqual(list(labels),r["choices"])
            return r["label"]
        verified=study.teach(self.record,self.store,replay)
        self.assertEqual(verified["rules"],self.record["rules"])
        self.assertEqual(verified["source_endpoint"]["mesh_id"],25)
        self.assertEqual(verified["changed_endpoint"]["mesh_id"],24)
        self.assertEqual(verified["property"],"material.color")
        rule,=verified["rules"]
        _,graph=_graph(self.store,verified["parent_graph"])
        with patch("moc_router_cycle.active_model",return_value={"rules":[rule],"generation":2}):
            self.assertEqual(study.named_link(self.store,verified["parent_graph"],graph,"Paint the sphere teal.")["material_id"],24)
            for prompt in ("Paint the ring teal.","Paint it teal.","Paint the sphere teal and shift the camera."):
                self.assertIsNone(study.named_link(self.store,verified["parent_graph"],graph,prompt))

    def test_invalid_scope_inapplicable_before_any_new_teacher_request(self):
        for field,value in (("teacher_id","wrong receipt"),("teacher_png","f"*64),("candidate_ids",[]),
                            ("prompt",self.record["prompt"].replace("upright","sideways"))):
            r={**self.record,field:value}
            self.assertIsNone(study.teach(r,self.store,lambda *a:self.fail("Invalid pair reached the teacher")))
        r=copy.deepcopy(self.record)
        r["parent_scene"]["revision"]["conversation_id"]="other"
        self.assertIsNone(study.teach(r,self.store,lambda *a:self.fail("Wrong conversation reached the teacher")))

    def test_ambiguous_meaning_and_shared_material_are_withheld(self):
        receipt=study.teach(self.record,self.store,lambda q,opts:opts[-1])
        self.assertEqual(receipt["decision"],"withheld")
        self.assertFalse(receipt["rules"])
        key=self.record["parent_graph"]
        d,g=_graph(self.store,key)
        rows=material_meshes(g)
        duplicate=next(m for m in rows if m["object"]=="sphere")
        with patch("scene_edit_feedback.material_meshes",return_value=[*rows,dict(duplicate,mesh_id=99)]):
            self.assertIsNone(study._owned(d,g,"sphere"))

    def test_full_reference_description_can_reach_generation(self):
        self.assertFalse(is_edit_request(self.record["prompt"]))
        self.assertTrue(is_edit_request("Make the sphere green."))
        self.assertTrue(is_edit_request("Make the same ring green."))
