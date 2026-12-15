"""Qualify a presentation-clause permutation, while preserving camera, material and layout."""
from pathlib import Path
import sys
import unittest

MODULE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MODULE))
import scene_binding
import scene_studio_learning as studio
from scene_program import compile_scene,material_meshes


class StudioOrderLearning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture=MODULE.parents[1]/"docs/experiments/2026-12-12-scene-rendering/studio-anpm-enabled"
        cls.source=(fixture/"scene.mjs").read_text()
        cls.graph=compile_scene(cls.source)
        cls.prompt=(fixture/"prompt.txt").read_text()
        primary,placement,view,style=cls.prompt.split(". ")
        cls.moved=style.rstrip(".")+". "+". ".join([primary,placement,view])+"."
        cls.desc=scene_binding.learn(cls.prompt,material_meshes(cls.graph))
        cls.changed=cls.moved.replace("tangerine-orange ring","green ring")
        cls.teacher=compile_scene(cls.source.replace("0xff8a2a","0x008000"))

    def test_real_numeric_ops_allow_a_new_order_and_fresh_port_binding(self):
        rule=studio.verify_lesson(self.changed,self.teacher,self.graph,self.desc,"E")
        self.assertTrue(rule)
        self.assertNotEqual(rule["target_program_sha256"],rule["proof"]["teacher_program_sha256"])
        self.assertNotIn(self.changed,str(rule))
        p=self.changed.replace("green ring","yellow torus").replace("cobalt-blue sphere","red ball")
        result=studio.bind_learned(p,self.desc,self.graph,rule)
        self.assertEqual(result[0],{16:0xffff00,24:0xff0000})
        self.assertEqual(result[1]["kind"],"learned_studio_clause_order")
        question,choices=studio.teacher_question(self.changed,studio.parse_request(self.changed),self.desc,self.graph)
        self.assertIn(self.changed,question)
        self.assertIn("tangerine-orange",question)
        self.assertEqual(choices,["E","X"])

    def test_refuses_unobserved_camera_lighting_relation_color_and_sequence(self):
        rule=studio.verify_lesson(self.changed,self.teacher,self.graph,self.desc,"E")
        for a,b in (("camera.position.set(3.2","camera.position.set(4.2"),
                    ("0x008000","0x0000ff"),("0xffffff, 2.4","0xffffff, 0.4"),
                    ("ring.position.set(-0.55","ring.position.set(-1.55")):
            altered=compile_scene(self.source.replace("0xff8a2a","0x008000").replace(a,b))
            self.assertIsNone(studio.verify_lesson(self.changed,altered,self.graph,self.desc,"E"),(a,b))
        for p in (self.changed.replace("to its right","to its left"),self.changed.replace("soft shadow","hard shadow"),
                  self.changed.replace("cool background","warm background"),
                  self.changed+" After that move the camera.",self.changed.replace("visible","hidden")):
            self.assertIsNone(studio.bind_learned(p,self.desc,self.graph,rule),p)
        self.assertIsNone(studio.verify_lesson(self.changed,self.teacher,self.graph,self.desc,"X"))
        self.assertIsNone(studio.parse_request(self.prompt))

    def test_outside_order_and_back_reference(self):
        primary,placement,view,style=self.prompt.split(". ")
        bad=". ".join([style.rstrip("."),placement,primary,view])+"."
        self.assertIsNone(studio.parse_request(bad))
        rule=studio.verify_lesson(self.changed,self.teacher,self.graph,self.desc,"E")
        other=". ".join([view,primary,placement,style.rstrip(".")])+"."
        self.assertNotEqual(studio.parse_request(other)["phrase"],rule["phrase"])
        self.assertIsNone(studio.bind_learned(other,self.desc,self.graph,rule))
