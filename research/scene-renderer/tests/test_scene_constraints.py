"""Development checks for a different pair of grounded objects and an immutable support."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scene_binding as binding


class ConstraintBindingTests(unittest.TestCase):
    def setUp(self):
        self.primary = {"geometry":"CylinderGeometry", "object":"body", "mesh_id":31, "material_id":28,
                        "material":"MeshStandardMaterial", "color":0xffe122}
        self.secondary = {"geometry":"SphereGeometry", "object":"ball", "mesh_id":55, "material_id":51,
                          "material":"MeshBasicMaterial", "color":0xda2222}
        self.source = ("Create a studio scene: a big vertical yellow cylinder sits on a white platform. "
                       "Position a smaller red sphere behind the cylinder and to its left. "
                       "View both objects from a slight angle. Use hard shadows and a warm backdrop.")
        self.query = ("Render a studio scene with a vertical large blue cylinder on a white platform. "
                      "Set a smaller green ball to the left of the cylinder and behind it. "
                      "Use a slightly angled view, a warm background and a hard shadow.")
        self.stored = binding.learn(self.source, [self.primary, self.secondary])
        self.assertIsNotNone(self.stored)

    def test_other_shapes_new_colors_property_order_and_directed_relations(self):
        edits, why = binding.bind_with_evidence(self.query, self.stored)
        self.assertEqual(edits, {28: 0x0000ff, 51: 0x008000})
        self.assertEqual(why["kind"], "typed_constraints")
        self.assertTrue(any(e["subject"] == 51 and e["relation"] == "behind" and e["target"] == 28
                            for e in why["relations"]))
        self.assertTrue(any(e["subject"] == 28 and e["target_type"] == "fixed surface" and
                            e["target"] == "white platform" for e in why["relations"]))
        self.assertEqual(binding.bind(self.query, json.loads(json.dumps(self.stored))), edits)

    def test_typed_match_retains_source_rgb_for_unmodified_material_arguments(self):
        text = self.query.replace("blue cylinder", "yellow cylinder").replace("green ball", "red ball")
        edits, why = binding.bind_with_evidence(text, self.stored)
        self.assertEqual((edits,why["kind"]), ({}, "typed_constraints"))
        self.assertEqual([o["requested_rgb"] for o in why["objects"]], [0xffe122,0xda2222])

    def test_change_or_omission_of_any_required_constraint_abstains(self):
        edits = [("large","small"), ("vertical ",""), ("white platform", "gray platform"),
                 ("smaller green","large green"), ("smaller green","smaller green or red"),
                 ("to the left of the cylinder","to the right of the cylinder"),
                 ("to the left of the cylinder","to the left of the ball"),
                 ("to the left of the cylinder","to the left of the platform"),
                 ("behind it","in front of it"), ("behind it","behind them"),
                 (" and behind it",""), ("slightly angled","overhead"),
                 ("a slightly angled view, ",""), ("hard shadow","soft shadow"),
                 ("warm background", "cool background"), ("warm background and ",""),
                 (" and a hard shadow","")]
        for old, new in edits:
            with self.subTest(old=old,new=new):
                self.assertIn(old, self.query)
                self.assertIsNone(binding.bind(self.query.replace(old,new), self.stored))
        for suffix in (" Add fog.", " Except for the foreground.", " Use a second camera.", " Do not render the ball."):
            with self.subTest(suffix=suffix):
                self.assertIsNone(binding.bind(self.query + suffix, self.stored))

    def test_original_and_material_slot_only_requests_skip_semantic_parser(self):
        with patch("scene_constraints.equivalent", side_effect=AssertionError("semantic parser on template hit")):
            self.assertEqual(binding.bind_with_evidence(self.source, self.stored), ({}, {"kind":"material_template"}))
            self.assertEqual(binding.bind(self.source.replace("red sphere", "#123456 sphere"), self.stored),
                             {51:0x123456})

    def test_visibility_needs_unique_supported_aperture(self):
        source = self.source.replace("a slight angle.", "a slight angle so the hole is visible.")
        query = self.query.replace("a slightly angled view,", "a slightly angled view to show the hole,")
        desc = binding.learn(source, [self.primary, self.secondary])
        self.assertIsNone(binding.bind(query, desc))


if __name__ == "__main__":
    unittest.main()
