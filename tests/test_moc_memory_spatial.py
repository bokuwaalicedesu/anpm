"""Exercise the native Memory viewer with the archived numerical graph and X11 input."""
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_memory import Projection, export_records
from moc_memory_desktop import ARCHIVES, COMPILED, LIVE, PAIRED, MemoryView

ARCHIVE = ROOT / "docs" / "experiments"


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg or X display required")
class SpatialMemoryTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.geometry("1180x780")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.absent_db = Path(temp.name) / "absent.sqlite"
        self.view = MemoryView(self.root, ARCHIVE, database=self.absent_db)
        self.canvas = self.view.canvas
        self.view.open_published(COMPILED)
        self.root.update()

    def settle(self):
        # Wait for the next frame as a mouse gesture can coalesce redraws.
        ready = tk.BooleanVar(self.root)
        self.root.after(32, ready.set, True)
        self.root.wait_variable(ready)
        self.root.update_idletasks()

    def drag(self, button, start, end):
        self.canvas.event_generate(f"<ButtonPress-{button}>", x=start[0], y=start[1])
        self.canvas.event_generate(f"<B{button}-Motion>", x=end[0], y=end[1])
        self.canvas.event_generate(f"<ButtonRelease-{button}>", x=end[0], y=end[1])
        self.settle()

    def test_entire_snapshot_then_click_result_and_inspect_ordered_operands(self):
        fixture = ARCHIVE / ARCHIVES[COMPILED][0]
        before = fixture.read_bytes()
        expected = Projection(export_records(fixture))
        self.assertEqual(self.view.mode.get(), "3D")
        self.assertEqual(self.view.focus_path.get(), "All pathways")
        self.assertEqual(set(self.view.coords), set(expected.nodes))
        self.assertCountEqual(self.view.projection.edges, expected.edges)
        self.assertEqual(len(self.canvas.find_withtag("spatial-edge")), len(expected.edges))
        for key, (x, y) in self.view.coords.items():
            # A neighboring label must not steal a click on this node center.
            hits = self.canvas.find_overlapping(x-.5, y-.5, x+.5, y+.5)
            targets = {tag.removeprefix("node:") for item in hits
                       for tag in self.canvas.gettags(item) if tag.startswith("node:")}
            self.assertEqual(targets, {key})
        self.assertEqual(len(expected.nodes), 22)
        self.assertEqual(sum(rel.startswith("Operand") for _, _, rel in expected.edges), 16)

        growth = next(r for r in expected.records if r.contract["operation"] == "increased_final")

        self.view.select(growth.key)
        storage = self.view.fields.get("1.0", "end")
        self.assertIn("Re-encoded from the displayed graph", storage)
        self.assertIn("Node opcodes", storage)
        self.assertNotIn("when serialized", storage)

        def pathway_color():
            return next(self.canvas.itemcget(item, "outline")
                        for item in self.canvas.find_withtag("node:" + growth.key)
                        if self.canvas.type(item) == "oval" and self.canvas.itemcget(item, "fill"))

        overview_color = pathway_color()
        self.view.focus_path.set(growth.title)
        self.view.focus_path.event_generate("<<ComboboxSelected>>")
        self.settle()
        self.assertEqual(set(self.view.coords), set(Projection([growth]).nodes))
        self.assertEqual(pathway_color(), overview_color)
        result_key = f"{growth.key}/{growth.graph['output']}"
        x, y = map(round, self.view.coords[result_key])
        self.assertTrue(0 < x < self.canvas.winfo_width() and 0 < y < self.canvas.winfo_height())
        self.view.inspector.select(2)  # The desktop may open on Memory use.
        self.canvas.event_generate("<Motion>", x=x, y=y)
        self.canvas.event_generate("<ButtonPress-1>", x=x, y=y)
        self.canvas.event_generate("<ButtonRelease-1>", x=x, y=y)
        self.settle()
        self.assertEqual(self.view.selected, result_key)
        self.assertEqual(self.view.inspector.index("current"), 0)
        self.assertIn("#0 base, #4 multiply", self.view.details.get("1.0", "end"))
        self.assertIn("Graph result", self.view.details.get("1.0", "end"))
        self.assertEqual(self.view.footprint["resident_bytes"], 4236)
        self.assertEqual(fixture.read_bytes(), before)

    def test_orbit_zoom_pan_refresh_reset_and_return_to_2d(self):
        initial = dict(self.view.coords)
        selected = self.view.selected
        angles = self.view.camera_yaw, self.view.camera_pitch
        zoom, pan = self.view.camera_zoom, self.view.camera_pan
        self.drag(1, (32, 28), (91, 59))
        self.assertNotEqual((self.view.camera_yaw, self.view.camera_pitch), angles)
        self.assertNotEqual(self.view.coords, initial)
        self.assertEqual(self.view.selected, selected)

        self.canvas.event_generate("<Button-4>", x=160, y=120)
        self.settle()
        self.assertGreater(self.view.camera_zoom, zoom)
        before_pan = self.view.camera_pan
        self.canvas.event_generate("<Shift-ButtonPress-1>", x=140, y=125)
        self.canvas.event_generate("<Shift-B1-Motion>", x=176, y=148)
        self.canvas.event_generate("<Shift-ButtonRelease-1>", x=176, y=148)
        self.settle()
        self.assertEqual(self.view.camera_pan, (before_pan[0] + 36, before_pan[1] + 23))
        pose = self.view.camera_yaw, self.view.camera_pitch, self.view.camera_zoom, self.view.camera_pan
        self.view.show()
        self.settle()
        self.assertEqual((self.view.camera_yaw, self.view.camera_pitch,
                          self.view.camera_zoom, self.view.camera_pan), pose)
        self.assertEqual(self.view.selected, selected)

        self.view.reset_camera()
        self.settle()
        self.assertEqual((self.view.camera_yaw, self.view.camera_pitch,
                          self.view.camera_zoom, self.view.camera_pan), (*angles, zoom, pan))
        self.view.mode_buttons["2D"].invoke()
        self.settle()
        self.assertEqual(self.view.mode.get(), "2D")
        self.assertIn(self.view.selected, self.view.projection.nodes)
        self.assertEqual(set(self.view.coords), set(self.view.projection.nodes))

    def test_switch_to_legacy_then_empty_live_source(self):
        self.view.open_published(PAIRED)
        self.settle()
        self.assertTrue(self.view.projection.records)
        self.assertTrue(all(r.graph is None for r in self.view.projection.records))
        self.assertIn("Next step", [rel for _, _, rel in self.view.projection.edges])
        self.assertEqual(set(self.view.coords), set(self.view.projection.nodes))
        self.view.source.set(LIVE)
        self.view.source.event_generate("<<ComboboxSelected>>")
        self.settle()
        self.assertIsNone(self.view.selected)
        self.assertFalse(self.view.coords)
        self.assertFalse(self.view.projection.nodes)
        self.assertEqual(self.view.browse.winfo_manager(), "place")
        self.assertFalse(self.absent_db.exists())
