"""Native inspection of parallel data and control connections in a packed CLI lesson."""
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import RamAdmissions
from moc_goods_apps import context
from moc_goods_ir import compile_actions
from moc_memory_desktop import MemoryView


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg or X display required")
class DecodedMemoryDesktopTests(unittest.TestCase):
    def test_each_parallel_arrow_is_individually_clickable_in_both_modes(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("1280x825")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = RamAdmissions(Path(tmp.name))
        program = ["e"*64, compile_actions("ARGS ARITY PARSE NATURAL APPLY LABEL").hex()]
        store.admit(context("python"), program, {})
        view = MemoryView(root, ROOT / "docs/experiments", database=store)
        view.show()
        root.update()
        rec, = view.projection.records
        a, b = [f"{rec.key}/{rec.decoded['action_nodes'][op]}" for op in ("ARGS", "ARITY")]
        edges = [e for e in view.projection.edges if e[:2] == (a, b)]
        self.assertEqual({e[2] for e in edges}, {"Argument strings", "Next step on success"})
        for mode in ("3D", "2D"):
            view.set_mode(mode)
            view.reset_camera()
            root.update()
            c = view.canvas
            for edge in edges:
                tag = f"edge:{view.projection.edges.index(edge)}"
                wire, = c.find_withtag(tag)
                ax, ay, mx, my, bx, by = c.coords(wire)
                t = 0.5
                # Tk smooth draws a quadratic spline with the middle point as its control.
                x = ax*(1-t)**2+2*mx*t*(1-t)+bx*t**2 - c.canvasx(0)
                y = ay*(1-t)**2+2*my*t*(1-t)+by*t**2 - c.canvasy(0)
                for event in ("<Motion>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                    c.event_generate(event, x=round(x), y=round(y))
                root.update()
                self.assertEqual(view.selected_edge, edge, mode)
                details = view.details.get("1.0", "end")
                self.assertIn(edge[2], details)
                self.assertIn("Read arguments", details)
                self.assertIn("Check field count", details)
            view.select(rec.key)
            self.assertIn("Instruction bytes", view.fields.get("1.0", "end"))
            self.assertNotIn(program[0], view.details.get("1.0", "end"))
