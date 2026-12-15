"""Read-only store access, graph semantics and analysis/trace boundaries."""
from contextlib import closing
import gc
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import Admissions
from moc_memory import Projection, Record, export_records, from_traces, live_records, op_types, paired_records
from moc_memory_desktop import LIVE, PAIRED, MemoryView

ARCHIVE = ROOT / "docs/experiments"
STUDY = ARCHIVE / "2026-12-07-skill-pairs/paired.json"
ORACLE = {"oracle": "fixture", "request_check": "passed"}
C = {"domain": "calendar", "bank": "a", "format": "iso"}


class MemoryTests(unittest.TestCase):
    def test_missing_and_empty_stores_are_read_only(self):
        with tempfile.TemporaryDirectory() as t:
            missing = Path(t) / "absent/empty.sqlite"
            self.assertEqual(live_records(missing), [])
            self.assertFalse(missing.parent.exists())
            db = Path(t) / "empty.sqlite"
            with closing(sqlite3.connect(db)) as connection:
                connection.execute("CREATE TABLE marker(v INTEGER)")
            before = db.read_bytes()
            self.assertEqual(live_records(db), [])
            self.assertEqual(db.read_bytes(), before)
            with closing(sqlite3.connect(db)) as connection:
                self.assertEqual(connection.execute("SELECT name FROM sqlite_master").fetchall(), [("marker",)])

    def test_each_contract_keeps_its_step_order_and_occurrences(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "demo ?#.db"
            admissions = Admissions(path)
            admissions.admit(C, ["start", "step", "step", "iso"], ORACLE)
            admissions.admit({**C, "format": "other"}, ["start", "iso"], ORACLE)
            g = Projection(live_records(path))
            root, = g.groups
            self.assertEqual(len(g.groups[root]), 2)
            self.assertEqual(len(g.nodes), 9)
            self.assertEqual(len(g.edges), 8)
            self.assertEqual(len(g.by_op[("calendar", "a", "step")]), 2)
            self.assertEqual(len(g.by_op[("calendar", "a", "start")]), 2)
            rec = next(r for r in g.records if r.contract == C)
            self.assertIn((rec.key+"/1", rec.key+"/2", "Next step"), g.edges)
            self.assertEqual(rec.provenance, ORACLE)
            self.assertEqual(rec.observed, {})

    def test_published_graph_uses_only_admitted_programs_and_preserves_evidence(self):
        rec, = paired_records(STUDY)
        self.assertEqual(rec.contract["domain"], "temperature_conversion")
        self.assertEqual(len(rec.program), 3)
        self.assertEqual(rec.observed["operations"][rec.program[0]]["input_value"], "175")
        self.assertEqual(op_types(rec, rec.program[0])[2], "Recorded operation trace")
        self.assertEqual(len(rec.provenance["changed_inputs"]), 4)
        self.assertNotIn("decision", rec.provenance)
        self.assertEqual(from_traces([{"admission":{"decision":"rejected","contract":C}, "candidate_program":["guess"]}]), [])
        with tempfile.TemporaryDirectory() as t:
            copy = Path(t) / "admissions.json"
            copy.write_text(json.dumps({"schema": "anpm.admission-snapshot.v1", "rows": [
                {"contract": rec.contract, "program": rec.program, "provenance": rec.provenance}]}))
            exported, = export_records(copy)
            self.assertEqual(exported.key, rec.key)
            self.assertFalse(exported.observed)

    @unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg or X display required")
    def test_empty_live_inspector_switch_to_snapshot_and_select_real_step(self):
        root = tk.Tk()
        # MemoryView and its lesson reference each other. Finalize their Tcl variables
        # on this thread after destroying the widgets and before the next worker starts.
        self.addCleanup(gc.collect)
        self.addCleanup(root.destroy)
        root.withdraw()
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "never-created.db"
            view = MemoryView(root, ARCHIVE, database=path)
            view.show()
            self.assertEqual(view.source.get(), LIVE)
            self.assertFalse(view.projection.nodes)
            self.assertEqual(view.browse.winfo_manager(), "place")
            view.browse.invoke()
            self.assertEqual(view.source.get(), PAIRED)
            record, = view.projection.records
            self.assertIn("policy", view.fields.get("1.0", "end"))
            view.select(record.key + "/1")
            self.assertIn("Output    347", view.details.get("1.0", "end"))
            self.assertIn("add_fahrenheit_offset", view.fields.get("1.0", "end"))
            self.assertNotIn("347", view.fields.get("1.0", "end"))
            view.select("domain:temperature_conversion")
            self.assertIn("domain", view.fields.get("1.0", "end"))
            view.source.set(LIVE)
            view.show()
            self.assertFalse(view.projection.nodes)
            self.assertFalse(path.exists())
