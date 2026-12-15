"""The desktop compares each measured execution path against the matching layout."""
import json
from pathlib import Path
import sys
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_consolidation_view import REPORT, graph_view, load
from moc_evidence import Study

class ConsolidationViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = ROOT / "docs/experiments" / REPORT
        cls.study = Study(report.parent, "Consolidation", "Measured comparison")
        cls.raw = json.loads(report.read_text())
        cls.decision = json.loads((report.parent / "decision.json").read_text())
        load(cls.study, cls.raw)

    def test_correct_comparison_for_each_measurement(self):
        rows = self.study.inspection["rows"]
        self.assertEqual(len(rows), len(self.raw["candidates"]) + 2)
        for row, arm in zip(rows, ("leased", "growing")):
            record = self.decision["measured"][arm]
            self.assertEqual(row["values"][0], "Deployment test")
            self.assertEqual(row["values"][3:], (f"{record['accounted_resident_bytes']:,}",
                             f"{record['public_p50_us']:.1f}",f"{record['public_p95_us']:.1f}"))
            details = dict(row["details"])
            self.assertIn("accounted serving memory", details["Gates that failed"])
            self.assertIn("Original generation retained", details["Personal store"])
        isolated = rows[2]
        self.assertEqual(isolated["values"][0], "Layout trial")
        selected = next(r for r in self.raw["candidates"] if r["id"] == self.raw["summary"]["challenger"])
        self.assertEqual(isolated["values"][3], f"{selected['accounted_resident_bytes']:,}")
        self.assertEqual(rows[0]["layout_graph"], isolated["layout_graph"])

    def test_graph_separates_nested_and_independent_helpers(self):
        rows = self.study.inspection["rows"]
        base, challenged = rows[0]["layout_graph"]
        self.assertFalse(base["helpers"])
        self.assertFalse(challenged["nested"])
        nested = next(r["layout_graph"][1] for r in rows if "(nested)" in r["values"][2])
        self.assertTrue(any("helper" in op for h in nested["helpers"] for op in h["operations"]))
        self.assertFalse(any("helper" in op for h in challenged["helpers"] for op in h["operations"]))
        self.assertEqual(len(base["callers"]), 4)

    def test_width_and_height_follow_the_native_inspector(self):
        try:
            window = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        try:
            frame = graph_view(window, self.study.inspection["rows"][0]["layout_graph"])
            frame.pack(fill="both", expand=True)
            canvas = next(w for w in frame.winfo_children() if isinstance(w, tk.Canvas))
            for width,height in ((1205,290),(835,205)):
                window.geometry(f"{width}x{height}")
                window.update()
                bbox = canvas.bbox("all")
                self.assertLessEqual(bbox[2], canvas.winfo_width())
                self.assertLessEqual(bbox[3], canvas.winfo_height())
                labels = [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]
                self.assertIn("Mathematics", labels)
                self.assertTrue(any("base × (rate ÷ 100)" in label for label in labels))
        finally:
            window.destroy()
