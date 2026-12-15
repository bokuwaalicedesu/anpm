import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scene_binding import bind, learn


def mesh(object_name, geometry, material, color, node):
    return dict(object=object_name, geometry=geometry, material_id=material, mesh_id=node,
                material="MeshStandardMaterial", color=color)


class SceneBindingTests(unittest.TestCase):
    def setUp(self):
        self.prompt = "Create a deep blue cone behind a scarlet-red ball. The camera should face north."
        self.meshes = [mesh("rear", "ConeGeometry", 35, 0x2048BB, 3),
                       mesh("front", "SphereGeometry", 28, 0xCA1A2A, 9)]
        self.route = learn(self.prompt, self.meshes)
        self.assertIsNotNone(self.route)

    def test_descriptor_keeps_compiler_ownership_and_exact_original_shades(self):
        self.assertEqual(bind(self.prompt, json.loads(json.dumps(self.route))), {})
        blue, red = self.route["ports"]
        self.assertEqual((blue["material_id"], blue["mesh_id"], blue["geometry"]), (35, 3, "ConeGeometry"))
        self.assertEqual((red["material_id"], red["mesh_id"], red["geometry"]), (28, 9, "SphereGeometry"))
        self.assertEqual((blue["teacher_rgb"], red["teacher_rgb"]), (0x2048bb, 0xca1a2a))
        self.assertEqual(bind(self.prompt.replace("Create", "Render").rstrip("."), self.route), {})

    def test_fixed_composition_without_color_ports_never_accepts_changed_constraints(self):
        question = "Generate a floating island with a cabin, bridge and small lake."
        scene = learn(question, self.meshes)
        self.assertEqual(scene["ports"], [])
        self.assertEqual(bind(question, scene), {})
        for changed in (question.replace("cabin", "tower"), question.replace("small", "large"),
                        question + " Paint the bridge blue."):
            self.assertIsNone(bind(changed, scene))
        self.assertIsNone(learn(question.replace("cabin", "red cabin"), self.meshes))
        self.assertIsNone(learn(question, []))
        self.assertIsNone(learn(question, [{"material_id": 3}]))

    def test_teacher_violet_binds_by_object_and_hex_stays_exact(self):
        prompt = "Render a violet ring and a red sphere."
        meshes = [mesh("ring", "TorusGeometry", 8, 0x7a4fd0, 4),
                  mesh("sphere", "SphereGeometry", 11, 0xd23b3b, 7)]
        for violet in (0x7a4fd0, 0xee82ee):
            route = learn(prompt, [{**meshes[0], "color": violet}, meshes[1]])
            self.assertEqual(bind(prompt, route), {})
            self.assertEqual(bind(prompt.replace("red sphere", "green sphere"), route), {11: 0x008000})
        for wrong in (0x0000ff, 0xff00ff, 0xff0000, 0x888888, 0x09030b):
            with self.subTest(wrong=hex(wrong)):
                self.assertIsNone(learn(prompt, [{**meshes[0], "color": wrong}, meshes[1]]))
        self.assertIsNone(learn(prompt.replace("violet", "#ee82ee"), meshes))
        self.assertIsNone(learn(prompt, [meshes[0], {**meshes[1], "color": 0x7a4fd0}]))

    def test_independent_and_combined_color_arguments(self):
        self.assertEqual(bind(self.prompt.replace("scarlet-red", "#0ac"), self.route), {28: 0x00aacc})
        self.assertEqual(bind(self.prompt.replace("deep blue", "orange"), self.route), {35: 0xffa500})
        self.assertEqual(bind(self.prompt.replace("scarlet-red", "purple").replace("deep blue", "#123123"),
                              self.route), {35: 0x123123, 28: 0x800080})
        self.assertEqual(bind(self.prompt.replace("deep blue", "scarlet-red"), self.route), {35: 0xCA1A2A})

    def test_duplicate_colors_resolve_from_geometry_ownership(self):
        prompt = self.prompt.replace("scarlet-red", "blue").replace("deep blue", "blue")
        data = learn(prompt, [self.meshes[0], {**self.meshes[1], "color": 0x102edd}])
        self.assertIsNotNone(data)
        self.assertEqual(bind(prompt.replace("blue cone", "gray cone"), data), {35: 0x808080})
        self.assertEqual(bind(prompt.replace("blue ball", "orange ball"), data), {28: 0xffa500})

    def test_wrong_shape_wrong_color_shared_material_or_multiple_owners_rejected(self):
        for meshes in ([self.meshes[0]], [{**self.meshes[0], "color": 0xffa500}, self.meshes[1]],
                       [{**self.meshes[0], "object": "sphere"}, self.meshes[1]],
                       self.meshes + [mesh("other", "PlaneGeometry", 35, 0x2048bb, 8)],
                       self.meshes + [mesh("other", "ConeGeometry", 42, 0x102edd, 8)],
                       [{**self.meshes[0], "material": "MeshNormalMaterial"}, self.meshes[1]],
                       [self.meshes[0], {}]):
            with self.subTest(meshes=meshes):
                self.assertIsNone(learn(self.prompt, meshes))
        self.assertIsNone(learn(self.prompt + " Include a cube.", self.meshes))
        for wording in ("not blue", "green-and-blue", "green and blue"):
            self.assertIsNone(learn(self.prompt.replace("deep blue", wording), self.meshes))

    def test_unknown_qualifiers_missing_or_new_scene_requirements_abstain(self):
        for updated in (self.prompt.replace("deep blue", "blue or green"), self.prompt.replace("scarlet-red ", ""),
                        self.prompt.replace("deep blue", "bluish-purple maybe"), self.prompt.replace("north", "east"),
                        self.prompt.replace("behind", "beside"), self.prompt + " Also include two cones.",
                        self.prompt.replace("cone", "sphere"), "Render a purple ball.", "Make it green."):
            with self.subTest(updated=updated):
                self.assertIsNone(bind(updated, self.route))
        self.assertIsNone(bind(self.prompt, None))

    def test_named_mesh_grounding_has_no_built_in_object_name_and_preserves_other_meshes(self):
        objects = [mesh("banner", "PlaneGeometry", 8, 0x0b5963, 10),
                   mesh("backdrop", "PlaneGeometry", 7, 0x0b5963, 9)]
        prompt = "Render a deep teal banner near a wall. Illuminate it from the side."
        route = learn(prompt, objects)
        self.assertEqual(route["ports"][0]["grounding"], "teacher_mesh_name")
        self.assertEqual(bind(prompt.replace("deep teal", "green"), route), {8: 0x008000})
        self.assertIsNone(bind(prompt.replace("banner", "backdrop"), route))
        self.assertIsNone(learn(prompt, [objects[1]]))
        self.assertIsNone(learn(prompt, [objects[0], {**objects[1], "object": "banner"}]))
        self.assertIsNone(learn(prompt, [{**objects[0], "color": 0xff0000}, objects[1]]))
