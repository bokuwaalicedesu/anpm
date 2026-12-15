"""Exercise route filters, zoom, canvas selection and drill-down in the WSLg atlas."""
import gc
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_pipeline_desktop import PipelineView, STUDY


@unittest.skipUnless(os.environ.get("DISPLAY"), "Requires WSLg/X")
class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("960x590")
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.archive = Path(self.tmp.name)
        self.view = PipelineView(self.root, self.archive)
        self.folder = self.archive / STUDY
        self.folder.mkdir()

    def test_dense_overview_navigation_and_trace_specific_note(self):
        self.root.geometry("690x520")
        v = self.view
        layout = dict(title="One reply", subtitle="Matched runs", width=1480, height=900,
                      nodes=[dict(id="forward", x=160, y=220, w=175, h=50, kind="engine",
                                  label="Middle blocks", detail="Visit each block.", routes=["control"])],
                      lanes=[], edges=[], route_notes={"defer":"The alternate request has its own transcript."})
        keys = ("overview", "anpm", "engine", "weights", "schedule", "layer", "reply", "learning", "worked")
        routes = {"all":"All routes", "control":"Inkling only", "defer":"Unclear → Inkling"}
        (self.folder/"atlas.json").write_text(json.dumps(dict(schema=1, routes=routes,
                                          scenes=[dict(layout, id=key) for key in keys])))
        v.open()
        self.root.update()
        tabs = list(v.scene_buttons.values())
        self.assertGreater(max(button.winfo_y() for button in tabs), 0)
        self.assertTrue(all(button.winfo_x()+button.winfo_width() <= v.tabs.winfo_width() for button in tabs))

        c = v.canvas
        self.assertLess(c.yview()[1], 1)
        c.event_generate("<Button-5>", x=200, y=140)
        self.assertGreater(c.yview()[0], 0)
        scene = v.scenes["overview"]
        def coordinates_under_pointer():
            z, ox, oy = v._layout(scene)
            return (c.canvasx(200)-ox)/z, (c.canvasy(140)-oy)/z
        before = coordinates_under_pointer()
        c.event_generate("<Control-Button-4>", x=200, y=140)
        self.assertIsNotNone(v.zoom)
        for old, new in zip(before, coordinates_under_pointer()):
            self.assertAlmostEqual(old, new, delta=2)
        v.fit()
        self.root.update()
        self.assertEqual(c.xview(), (0.0, 1.0))
        self.assertEqual(c.yview(), (0.0, 1.0))
        v.scene_buttons["reply"].invoke()
        v.choose_route("defer")
        self.assertIn("own transcript", v.detail_text.get("1.0", "end"))

    def test_image_routes_have_their_own_miss_and_preserve_conventional_drill_down(self):
        v = self.view
        v.folder = ROOT / "docs/experiments" / STUDY
        v.open()
        self.root.update()
        v.scene_buttons["images"].invoke()
        v.choose_route("scene-miss")
        self.assertEqual(v.route_box.get(), "ANPM only · no match")
        self.assertIn("No renderer call", v.example_text.get("1.0", "end"))
        canvas = v.canvas
        def fill(node):
            return canvas.itemcget(canvas.find_withtag("node." + node)[0], "fill")
        self.assertEqual(fill("renderer"), "#f4f6f5")
        self.assertNotEqual(fill("stop"), "#f4f6f5")
        v.choose_route("hit")
        self.assertEqual(fill("inkling"), "#f4f6f5")
        self.assertNotEqual(fill("renderer"), "#f4f6f5")
        self.assertIn("0 prompt + 0 decode", v.example_text.get("1.0", "end"))
        v.choose_route("hybrid")
        self.assertNotEqual(fill("verify"), "#f4f6f5")
        self.assertIn("second render", v.example_text.get("1.0", "end"))
        v.choose_route("scene-miss")
        v.scene_buttons["engine"].invoke()
        self.assertEqual(v.route, "all")
        self.assertNotIn("scene-miss", v.routes)
        v.choose_route("defer")
        self.assertEqual(v.route_box.get(), "Unclear → Inkling")
        self.root.update()
        self.assertTrue(all(b.winfo_x()+b.winfo_width() <= v.tabs.winfo_width() for b in v.scene_buttons.values()))

    def test_default_teaching_routes_show_verification_and_advisory_review(self):
        self.root.geometry("1280x825")
        v = self.view
        v.folder = ROOT / "docs/experiments" / STUDY
        v.open()
        self.root.update()
        v.scene_buttons["teaching"].invoke()
        v.choose_route("inquiry")
        canvas = v.canvas

        def active(name):
            return canvas.itemcget(canvas.find_withtag("node." + name)[0], "fill") != "#f4f6f5"

        self.assertTrue(active("fivew"))
        self.assertFalse(active("record"))
        self.assertIn("missing sketch", v.example_text.get("1.0", "end").replace("-", " "))
        v.choose_route("sleep")
        self.assertTrue(active("queue") and active("sleep"))
        self.assertFalse(active("execute"))
        v.choose_route("house")
        v.fit()
        self.root.update()
        rect = canvas.find_withtag("node.test")[0]
        left, top, right, bottom = canvas.coords(rect)
        x = round((left + right) / 2 - canvas.canvasx(0))
        y = round((top + bottom) / 2 - canvas.canvasy(0))
        canvas.event_generate("<Motion>", x=x, y=y)
        canvas.event_generate("<Button-1>", x=x, y=y)
        self.assertEqual(v.selected, "test")
        v.drill.invoke()
        self.assertEqual((v.scene_id, v.route), ("teaching-examples", "house"))
        self.assertTrue(active("freeze") and active("material"))
        self.assertFalse(active("agenda"))
        v.choose_route("concept")
        self.assertTrue(active("agenda") and active("repeat"))
        self.assertFalse(active("scope"))

    def test_missing_then_populated_archive_and_inspection(self):
        v = self.view
        v.open()
        self.assertIn("atlas.json", v.detail_text.get("1.0", "end"))
        routes = {"all": "All routes", "control": "Inkling only", "hybrid": "Inkling + ANPM", "hit": "ANPM only"}
        left = dict(id="A", x=35, y=52, w=100, h=38, label="Contract lookup", detail="Reads the graph.",
                    routes=["hybrid","hit"], kind="anpm", drill="anpm")
        right = dict(id="B", x=180, y=52, w=100, h=38, label="Inkling", detail="Model inference",
                     routes=["control","hybrid"], kind="engine")
        scene = dict(id="overview", title="Overview", subtitle="Request flow", width=320, height=140,
                     nodes=[left,right], lanes=[dict(x=5,y=5,w=310,h=120,label="Lane",color="#eef6ef")],
                     edges=[{"from":"A","to":"B","points":[[135,71],[180,71]],"routes":["hybrid"],
                             "label":"miss","lx":158,"ly":59,"style":"dashed"}])
        (self.folder/"atlas.json").write_text(json.dumps(dict(schema=1, routes=routes,
                                               scenes=[scene, dict(scene, id="anpm", title="ANPM")])))

        v.open()
        self.root.update()
        self.assertGreater(len(v.canvas.find_withtag("component")), 0)
        edges = v.canvas.find_all()
        self.assertTrue(any(v.canvas.type(i) == "line" and v.canvas.itemcget(i,"arrow")=="last" for i in edges))
        v.choose_route("hit")
        self.assertEqual(v.route_box.get(), "ANPM only")
        self.assertEqual(v.canvas.itemcget(v.canvas.find_withtag("node.B")[0], "fill"), "#f4f6f5")
        self.assertNotEqual(v.canvas.itemcget(v.canvas.find_withtag("node.A")[0], "fill"), "#f4f6f5")
        self.assertIn("No measured example", v.example_text.get("1.0","end"))
        tags = v.canvas.find_withtag("node.A")
        x1,y1,x2,y2 = v.canvas.coords(tags[0])
        x, y = round((x1+x2)/2), round((y1+y2)/2)
        v.canvas.event_generate("<Motion>", x=x, y=y)
        v.canvas.event_generate("<Button-1>", x=x, y=y)
        self.assertEqual(v.selected, "A")
        self.assertIn("Reads the graph.", v.detail_text.get("1.0","end"))
        self.assertTrue(v.drill.winfo_manager())
        v.drill.invoke()
        self.assertEqual((v.scene_id,v.route), ("anpm","hit"))
        v.adjust_zoom(1.25)
        self.assertIsNotNone(v.zoom)
        v.fit()
        self.assertIsNone(v.zoom)
        (self.folder/"examples.json").write_text(json.dumps(dict(anpm_only={
            "prompt":"Fixture prompt", "wall_ms":3.5, "answer":"42", "prompt_rows":0,"decode_rows":0})))
        v.open()
        self.assertIn("Fixture prompt", v.example_text.get("1.0","end"))
        self.assertIn("0 prompt + 0 decode", v.example_text.get("1.0","end"))


if __name__ == "__main__":
    unittest.main()
