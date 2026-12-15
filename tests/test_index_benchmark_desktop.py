"""The native inspector reads the published comparison independently of the live store."""
import gc
import json
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from desktop_sizes import format_size, measured_sizes
from moc_index_benchmark_desktop import STUDY
from moc_memory_desktop import MemoryView
from moc_ram import RamAdmissions


class SizeDisplayTests(unittest.TestCase):
    def test_units_and_exact_detail(self):
        self.assertEqual(format_size(218413, exact=True), "213.29 KiB (218,413 B)")
        self.assertEqual(format_size(1024**3), "1 GiB")
        self.assertEqual(format_size(-64*1024**2), "-64 MiB")
        self.assertEqual(format_size(7, exact=True), "7 B")
        self.assertEqual(format_size(None), "Unmeasured")

    def test_archived_measurement_units(self):
        self.assertEqual(measured_sizes("196,215 B → 218,413 B"), "191.62 → 213.29 KiB")
        self.assertEqual(measured_sizes("2048 to 2047 B"), "2 to 2 KiB (-1 B)")
        self.assertEqual(measured_sizes("1024 / 2048", "Checkpoint bytes"), "1 / 2 KiB")
        self.assertEqual(measured_sizes("+4,096 B"), "+4 KiB")
        self.assertEqual(measured_sizes("1,048,576 KiB"), "1 GiB")
        self.assertEqual(measured_sizes("11,011 added bytes"), "10.75 KiB added")
        self.assertEqual(measured_sizes("6/8", "RAM"), "6/8")
        self.assertEqual(measured_sizes("4,096 tokens"), "4,096 tokens")


@unittest.skipUnless(os.environ.get("DISPLAY"), "Requires WSLg or X")
class IndexBenchmarkDesktopTests(unittest.TestCase):
    def test_tab_loads_published_metrics_and_overhead_when_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            archive = base / "archive"
            root = tk.Tk()
            self.addCleanup(gc.collect)  # Runs on the Tk thread after destroy.
            self.addCleanup(root.destroy)
            view = MemoryView(root, archive, database=RamAdmissions(base / "store"))
            view.show()
            tab = view.index_benchmark
            view.inspector.select(tab)
            root.update()
            self.assertIn("unavailable", tab.notes.get("1.0", "end"))
            self.assertFalse(tab.table.winfo_manager())

            file = archive / STUDY
            file.parent.mkdir(parents=True)
            def metrics(ram, median, upper):
                return dict(ram_bytes=ram, lookup_p50_ns=median, lookup_p95_ns=upper,
                            id_p50_ns=median - 10, id_p95_ns=upper - 10)
            file.write_text(json.dumps(dict(
                schema="anpm.packed-index-study.v1", count=2,
                rows=dict(python=metrics(2000, 4000, 5000), python_frozen=metrics(1500, 3000, 4500),
                          cpp=metrics(1000, 2000, 3500)),
                oven=dict(entry_bytes=212, contract_id_bytes=32, graph_bytes=9,
                          key_header_bytes=33, nodes_header_bytes=33, edges_header_bytes=33, resident_tuple_bytes=72))))
            view.show()
            self.assertIn("2 frozen pathways", tab.title.cget("text"))
            rows = [tab.table.item(i, "values") for i in tab.table.get_children()]
            self.assertEqual(rows[0], ("Resident RAM", "1.95 KiB", "1.46 KiB", "1,000 B"))
            self.assertEqual(rows[1], ("Contract median", "4.00 µs", "3.00 µs", "2.00 µs"))
            self.assertEqual(rows[4], ("ID p95", "4.99 µs", "4.49 µs", "3.49 µs"))
            text = tab.notes.get("1.0", "end")
            self.assertIn("1.95 KiB (2,000 B)", text)
            self.assertIn("171 B object overhead", text)
            self.assertIn("72 B   Record tuple", text)
            with patch.object(Path, "read_bytes", side_effect=AssertionError("Reread study")):
                tab.refresh()

            file.write_text("{}")
            tab.refresh()
            self.assertIn("Could not read", tab.notes.get("1.0", "end"))
            self.assertFalse(tab.table.winfo_manager())
            self.assertFalse((base / "store").exists())
