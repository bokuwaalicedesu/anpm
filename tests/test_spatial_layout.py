import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_memory import Projection, Record, export_records
from moc_spatial_layout import Camera, layout


class SpatialLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        records = export_records(ROOT / "docs/experiments/2026-12-07-ram-pathways/learned-graph.json")
        cls.graph = Projection(records)
        cls.world = layout(cls.graph)

    def test_every_graph_key_has_a_location_and_operands_precede_consumers(self):
        self.assertEqual(set(self.world), set(self.graph.nodes))
        for source, target, _ in self.graph.edges:
            self.assertLess(self.world[source][1], self.world[target][1])
        self.assertEqual(len(set(self.world.values())), len(self.world))

    def test_each_procedure_owns_a_separate_plane_and_keeps_identity_on_focus(self):
        depths = []
        for record in self.graph.records:
            level = self.world[record.key][2]
            depths.append(level)
            focused = layout(Projection([record]))
            self.assertTrue(set(focused) <= set(self.world))
            for i in range(len(record.program)):
                key = f"{record.key}/{i}"
                self.assertEqual(self.world[key][2], level)
                self.assertEqual(focused[key][1], self.world[key][1])
        self.assertEqual(len(set(depths)), len(depths))

    def test_legacy_linear_records_and_distinct_domains(self):
        temp = Record({"domain": "temperature"}, ["bind", "add"], {})
        other = Record({"domain": "calendar"}, ["bind", "format"], {})
        graph = Projection([temp, other])
        world = layout(graph)
        self.assertEqual(set(world), set(graph.nodes))
        self.assertNotEqual(world[temp.key][0], world[other.key][0])
        self.assertLess(world[temp.key + "/0"][1], world[temp.key + "/1"][1])

    def test_home_camera_fits_all_records_with_padding(self):
        for width, height in ((420, 560), (740, 440), (1200, 500)):
            cam = Camera(self.world, width, height)
            for point in self.world.values():
                x, y, _ = cam.project(point)
                self.assertGreaterEqual(x, 66-1e-8)
                self.assertLessEqual(x, width-66+1e-8)
                self.assertGreaterEqual(y, 46-1e-8)
                self.assertLessEqual(y, height-46+1e-8)

    def test_orbit_changes_depth_order_and_pan_and_zoom_have_independent_effects(self):
        world = {"back": (0, 0, -1), "front": (0, 0, 1)}
        front = Camera(world, 400, 300, yaw=0, pitch=0)
        reverse = Camera(world, 400, 300, yaw=180, pitch=0)
        a, b = (front.project(p) for p in world.values())
        ar, br = (reverse.project(p) for p in world.values())
        self.assertLess(a[2], b[2])
        self.assertGreater(ar[2], br[2])
        self.assertEqual(front.scale, reverse.scale)
        shifted = Camera(world, 400, 300, yaw=0, pitch=0, zoom=2, pan=(18,-7))
        self.assertEqual(shifted.scale, 2*front.scale)
        self.assertEqual(shifted.project(shifted.center)[:2], (218,143))

    def test_empty_and_initially_tiny_viewports(self):
        self.assertEqual(layout(Projection([])), {})
        for points in ({}, self.world):
            cam = Camera(points, 1, 1)
            self.assertGreater(cam.scale, 0)
            self.assertTrue(all(math.isfinite(v) for v in cam.project((1.0, 1.0, 1.0))))
