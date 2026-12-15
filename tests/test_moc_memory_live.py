"""A native question, admitted graph and a differently phrased hit use the same durable store."""
import gc
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import RamAdmissions
from moc_memory_desktop import COMPILED, LIVE, MemoryView
from moc_memory_live import PROMPTS


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg or X required")
class LiveMemoryTests(unittest.TestCase):
    def setUp(self):
        # Other suites can leave Tcl finalizers pending. They must run before
        # this case creates a background worker on a different thread.
        gc.collect()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = tk.Tk()
        self.addCleanup(self.close_window)
        self.root.geometry("1100x740")
        self.production = RamAdmissions(Path(temp.name) / "normal")
        self.view = MemoryView(self.root, ROOT / "docs/experiments", database=self.production)
        self.lesson = self.view.lesson
        self.lesson.frame_ms = 15
        self.view.show()
        self.lesson.new_button.invoke()
        self.root.update()

    def close_window(self):
        # Collect Tk variables on their owning thread before a later test starts a worker.
        self.root.destroy()
        self.view = self.lesson = self.root = None
        gc.collect()

    def wait(self, condition):
        end = time.monotonic() + 12
        while not condition():
            self.root.update()
            if time.monotonic() > end:
                self.fail("Timed out: " + str(self.lesson.status["text"]))
            time.sleep(.004)
        self.root.update_idletasks()

    def teacher(self, answer):
        return {"id":"test-teacher", "route":"inkling", "answer":answer, "finish_reason":"eos",
                "engine_timings":{}, "prompt_rows":30, "decode_rows":30}

    def test_cold_admission_and_changed_input_warm_hit(self):
        l = self.lesson
        session_label = self.view.source.get()
        store = self.view.active_store
        release_teacher = threading.Event()
        self.addCleanup(release_teacher.set)
        def slow_teacher(*args, **kwargs):
            release_teacher.wait(10)
            return self.teacher("220 litres\n200 + 200 * 0.10 = 220 litres")
        with patch("moc_client.native_control", side_effect=slow_teacher) as native:
            l.ask.invoke()
            self.wait(lambda: l.gate.get("decision") == "miss")
            self.assertTrue(l.busy)
            self.assertEqual(self.view.projection.nodes, {})
            self.assertFalse(l.frames_shown)
            release_teacher.set()
            self.wait(lambda: bool(l.hidden))
            self.assertEqual(l.engine, "Inkling")
            self.assertIn("220", l.answer)
            # Progressive disclosure, including arrows only after both endpoint nodes appear.
            self.assertLess(len(self.view.canvas.find_withtag("spatial-edge")), len(self.view.projection.edges))
            self.wait(lambda: not l.busy)
            self.assertEqual(l.last_run["admission"]["decision"], "admitted")
            self.assertEqual(l.route, "ANPM miss → Inkling + pathway learning")
            self.assertEqual(l.prompt.get(), PROMPTS[1])
            self.assertTrue(all(action == "form" for action, _ in l.frames_shown))
            self.assertEqual({k for _, k in l.frames_shown}, set(self.view.projection.nodes))
            self.assertEqual(RamAdmissions(store.path).records(), store.records())
            checkpoint, = store.path.glob("*.apm")
            before = checkpoint.stat().st_mtime_ns
            l.ask.invoke()
            self.wait(lambda: not l.busy)
            self.assertEqual(native.call_count, 1)
        self.assertEqual(l.route, "ANPM only")
        self.assertIn("ANPM only", l.status.cget("text"))
        self.assertEqual(l.engine, "ANPM")
        self.assertIn("70.5 kg", l.last_run["answer"])
        self.assertEqual(l.last_run["prompt_rows"] + l.last_run["decode_rows"], 0)
        self.assertEqual(checkpoint.stat().st_mtime_ns, before)
        expected = [s["details"] for s in l.last_run["stages"] if "node" in s["details"] and s["status"] == "ok"]
        self.assertEqual(list(l.trace_values.values()), expected)
        self.assertEqual([action for action, _ in l.frames_shown], ["execute"] * len(expected))
        self.assertEqual(l.trace_values[l.active_key]["output_value"], "70.5")
        self.assertTrue(self.view.canvas.find_withtag("trace-active"))
        self.assertIn("70.5", self.view.request_fields.get("1.0", "end"))
        runs = [json.loads(path.read_bytes()) for path in (store.path/"requests").glob("*.json")]
        self.assertCountEqual([run["route_label"] for run in runs],
                              ["ANPM only", "ANPM miss → Inkling + pathway learning"])
        self.assertFalse(self.production.records())
        self.view.open_published(COMPILED)
        self.assertFalse(l.lit)
        self.assertFalse(l.panel.winfo_ismapped())
        self.view.source.set(session_label)
        self.view.show()
        self.assertEqual(len(self.view.projection.records), 1)
        l.new_experiment()
        self.assertFalse(self.view.projection.records)
        self.assertTrue(checkpoint.exists())

    def test_rejected_teacher_never_reveals_a_candidate_graph(self):
        with patch("moc_client.native_control", return_value=self.teacher("Wrong answer")):
            self.lesson.submit()
            self.wait(lambda: not self.lesson.busy)
        self.assertEqual(self.lesson.last_run["admission"]["decision"], "rejected")
        self.assertEqual(self.lesson.route, "ANPM → Inkling fallback")
        self.assertFalse(self.lesson.frames_shown)
        self.assertFalse(self.view.active_store.records())
        self.assertFalse(self.view.canvas.find_withtag("trace-active"))
