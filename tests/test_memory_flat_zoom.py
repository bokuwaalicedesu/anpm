import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_memory_desktop import COMPILED, MemoryView


@unittest.skipUnless(os.environ.get("DISPLAY"), "Requires the native WSLg display")
class FlatZoomTests(unittest.TestCase):
    def test_wheel_scales_nodes_text_and_keeps_pointer_and_picking(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("1120x740")
        with tempfile.TemporaryDirectory() as d:
            view = MemoryView(root, ROOT/"docs/experiments", database=Path(d)/"unused.db")
            view.open_published(COMPILED)
            view.set_mode("2D")
            root.update()
            c = view.canvas
            key = view.projection.records[0].key
            # Node centers are measured in canvas space; zoom around a visible pathway.
            x,y = view.coords[key]
            ax,ay = round(x-c.canvasx(0)),round(y-c.canvasy(0))
            self.assertLess(ax,c.winfo_width())
            tag = "flat-key:"+key
            caption = lambda: next(i for i in c.find_withtag(tag) if c.type(i)=="text")
            initial_font = c.itemcget(caption(),"font")
            c.event_generate("<Button-4>",x=ax,y=ay)
            root.update()
            self.assertGreater(view.flat_zoom,1)
            self.assertNotEqual(c.itemcget(caption(),"font"),initial_font)
            x2,y2 = view.coords[key]
            self.assertAlmostEqual(x2-c.canvasx(0),ax,delta=2)
            self.assertAlmostEqual(y2-c.canvasy(0),ay,delta=2)
            c.event_generate("<Motion>",x=ax,y=ay)
            c.event_generate("<ButtonPress-1>",x=ax,y=ay)
            c.event_generate("<ButtonRelease-1>",x=ax,y=ay)
            self.assertEqual(view.selected,key)
            c.event_generate("<Button-5>",x=ax,y=ay)
            self.assertAlmostEqual(view.flat_zoom,1)
            view.reset_camera()
            root.update()
            self.assertLess(view.flat_zoom,1)
            self.assertGreater(c.xview()[1],0.99)
            self.assertGreater(c.yview()[1],0.99)
            view.set_mode("3D")
            self.assertEqual(view.camera_zoom,1)
            self.assertTrue(view.world)
