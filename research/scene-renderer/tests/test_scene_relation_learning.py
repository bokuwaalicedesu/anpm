"""Learn from a nominated fallback's two typed roles; runtime color/geometry guards."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

MODULE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MODULE))
import scene_binding
import scene_relation_learning as relations
from scene_program import compile_scene,material_meshes

PILOT=MODULE.parents[1]/"docs/experiments/2026-12-12-scene-router-transfer/teacher-pilot"
SOURCE="Draw a blue cone to the left of a red cube."
LESSON="Render a blue cone on the left-hand side of a red cube."


class SceneRelationLearning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=(PILOT/"fixture.mjs").read_text()
        cls.graph=compile_scene(cls.source)
        cls.descriptor=scene_binding.learn(SOURCE,material_meshes(cls.graph))
        # A separately authored teacher image can vary in framing and dimensions.
        cls.teacher=compile_scene(cls.source.replace("1.4,0,0","1.6,0,0").replace("0,0,8","0,0,9"))

    def qualify(self, prompt=LESSON, teacher=None, target=None, descriptor=None, label="L"):
        return relations.verify_lesson(prompt,self.teacher if teacher is None else teacher,
                                       self.graph if target is None else target,
                                       self.descriptor if descriptor is None else descriptor,label)

    def test_compile_rule_from_independent_teacher_and_target_with_fresh_colors(self):
        rule=self.qualify()
        self.assertTrue(rule)
        self.assertNotEqual(rule["target_program_sha256"],rule["proof"]["teacher_program_sha256"])
        changed=relations.bind_learned("Please show a green cone on the left hand side of a pink box.",
                                      self.descriptor,self.graph,rule)
        changes, trace=changed
        self.assertEqual(set(changes.values()),{0x008000,0xffc0cb})
        self.assertEqual(trace["kind"],"learned_horizontal_relation")
        self.assertEqual(trace["objects"][0]["noun"],"cone")
        self.assertIsNone(relations.bind_learned(LESSON,self.descriptor,self.teacher,rule))
        self.assertIsNone(relations.bind_learned(LESSON.replace("blue cone","blue box").replace("red cube","red cone"),
                                                self.descriptor,self.graph,rule))
        left,right=rule["proof"]["teacher_ndc_x"]
        self.assertLess(left[1],right[0])

    def test_inverse_relation_needs_separate_nomination_and_swaps_ports(self):
        prompt="Make a red cube lying on the right side of a blue cone."
        self.assertIsNone(self.qualify(prompt,label="L"))
        rule=self.qualify(prompt,label="R")
        self.assertTrue(rule)
        changes,info=relations.bind_learned(prompt.replace("red cube","teal box").replace("blue","yellow"),
                                           self.descriptor,self.graph,rule)
        self.assertEqual(changes[info["objects"][0]["material_id"]],0x008080)
        self.assertEqual(changes[info["objects"][1]["material_id"]],0xffff00)

    def test_complete_scope_and_unsupported_constraints_reject(self):
        rule=self.qualify()
        for value in ("is not to the left of","touching the left side of","far to the left of",
                      "twice as large and left of","to the left of or right of","behind"):
            p=LESSON.replace("on the left-hand side of",value)
            with self.subTest(phrase=value):
                self.assertIsNone(relations.parse_request(p))
                self.assertIsNone(self.qualify(p))
                self.assertIsNone(relations.bind_learned(p,self.descriptor,self.graph,rule))
        self.assertIsNone(relations.parse_request(LESSON+" Rotate the camera."))
        self.assertIsNone(relations.bind_learned(SOURCE,self.descriptor,self.graph,rule))
        for label in ("X","R","maybe",None):
            self.assertIsNone(self.qualify(label=label))
        self.assertFalse(relations.supports_target({},self.graph,self.descriptor))

    def test_colors_camera_direction_overlaps_and_unsupported_accessories(self):
        for bad in (self.source.replace("0x0000ff","0xffff00"),self.source.replace("0,0,8","0,0,-8"),
                    self.source.replace("-1.4,0,0","1.1,0,0")):
            with self.subTest(source=bad):
                self.assertIsNone(self.qualify(teacher=compile_scene(bad)))
        elevated=self.source.replace("scene.add(cone,block);","""
          const prop = new THREE.Mesh(new THREE.SphereGeometry(0.2),new THREE.MeshBasicMaterial());
          prop.position.set(0,1,0);
          scene.add(cone,block,prop);
        """)
        self.assertIsNone(self.qualify(teacher=compile_scene(elevated)))
        wrong=deepcopy(self.descriptor)
        wrong["template"]=["right" if v=="left" else v for v in wrong["template"]]
        self.assertIsNone(self.qualify(descriptor=wrong))

    def test_descriptor_ownership_and_shared_material_cannot_pass(self):
        for edit in ("wrong_port","missing_port","additional_requirement"):
            bad=deepcopy(self.descriptor)
            if edit=="wrong_port":bad["ports"][0]["material_id"]=bad["ports"][1]["material_id"]
            if edit=="missing_port":bad["ports"].pop()
            if edit=="additional_requirement":bad["template"].extend(["and","zoom","in"])
            self.assertIsNone(self.qualify(descriptor=bad))
        shared=self.source.replace("new THREE.MeshBasicMaterial({color:0xff0000})","blueMat").replace(
            "const cone =","const blueMat=new THREE.MeshBasicMaterial({color:0x0000ff}); const cone =").replace(
            "new THREE.MeshBasicMaterial({color:0x0000ff}));","blueMat);")
        self.assertIsNone(self.qualify(teacher=compile_scene(shared)))
