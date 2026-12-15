import json
from pathlib import Path
import tempfile
import unittest

from moc_scene_teaching_view import scene_review, teaching_fields


class SceneTeachingViewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name)
        self.journal = self.store/"router-teaching-v1"
        for folder in ("pending","done","holdouts"):
            (self.journal/folder).mkdir(parents=True)
        self.key = "d"*64
        self.record = dict(id=self.key, kind="scene", parent_scene={"revision":"parent"},
                           prompt="Paint one ring blue.", teacher_id="inkling", request_id="ask")
        self.proof = self.store/"transfer.json"
        self.proof.write_text(json.dumps(dict(work_id=self.key,passed=True,teacher_positions=0,route="ANPM only",
                                              protected_pixels=260,changed_outside=0)))

    def test_queue_promotion_and_holdout_are_separate(self):
        p=self.journal/"pending"/(self.key+".json")
        p.write_text(json.dumps(self.record))
        request=dict(id=self.key)
        view=scene_review(self.store,request,"inkling",request_id="ask",holdout=self.proof)
        self.assertEqual(dict(teaching_fields(view))["Scene edit teaching"],"Observed · waiting for teacher review")
        self.record.update(decision="verified",property="material.color",votes=dict(request="RING_COLOR"),
                           source_endpoint=dict(object="ring",mesh_id=17,material_id=16,color=255,geometry="TorusGeometry"))
        (self.journal/"done"/p.name).write_text(json.dumps(self.record))
        view=scene_review(self.store,request,"inkling",request_id="ask",holdout=self.proof)
        self.assertEqual(view["state"],"done")
        fields=dict(teaching_fields(view))
        self.assertIn("mesh 17",fields["Original scene"])
        self.assertEqual(fields["Independent third scene"],"Passed")
        self.assertIsNone(scene_review(self.store,request,"other"))
        self.assertIsNone(scene_review(self.store,request,"inkling",request_id="other"))

    def test_no_attachment_to_unrelated_lesson_or_prompt(self):
        self.record.update(decision="withheld",reason="Teacher disagreement")
        (self.journal/"last-scene-edit.json").write_text(json.dumps(dict(id=self.key)))
        (self.journal/"done"/(self.key+".json")).write_text(json.dumps(self.record))
        self.proof.write_text(json.dumps(dict(work_id="a"*64,passed=True)))
        fields=dict(teaching_fields(scene_review(self.store,holdout=self.proof)))
        self.assertIn("Withheld",fields["Scene edit teaching"])
        self.assertIn("No separate",fields["Independent third scene"])
        self.assertIsNone(scene_review(self.store,dict(id="../../not-a-key"),"inkling"))
