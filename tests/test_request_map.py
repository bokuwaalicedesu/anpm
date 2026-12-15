"""Capture the distinction between model work, admitted learning and asynchronous sleep."""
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
from moc_desktop import CompositionView
from moc_request_map import BOXES, observed
from moc_sleep_controls import SleepControls


def mixed_case():
    path = ROOT / "docs/experiments/2026-12-12-subtask-learning/results.json"
    return json.loads(path.read_bytes())["cases"][0]


class RecordedEvents(unittest.TestCase):
    def test_partial_teacher_and_learning(self):
        report = mixed_case()
        highlights = observed(report)
        self.assertEqual(highlights["native"], "Unresolved clause")
        self.assertEqual(highlights["decode"], "330 decode positions")
        self.assertTrue({"plan", "finish", "validation", "publish"} <= highlights.keys())
        self.assertTrue({"sleep", "compare", "promote"}.isdisjoint(highlights))
        self.assertEqual(observed({"route": "inkling", "_running": True}), {"normalize": "Request received"})

    def test_local_conditional_never_lights_teacher(self):
        path = ROOT / "docs/experiments/2026-12-12-conditional-planner/personal-restart.json"
        highlights = observed(json.loads(path.read_bytes()))
        self.assertTrue({"plan", "finish", "route", "admission"} <= highlights.keys())
        self.assertTrue({"native", "tokens", "prefill", "decode", "reply", "publish"}.isdisjoint(highlights))


@unittest.skipUnless(os.environ.get("DISPLAY"), "Requires a native display")
class NativeInspection(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()

    def tearDown(self):
        self.root.destroy()

    def test_selecting_background_component_on_live_run(self):
        self.root.geometry("910x700")
        view = CompositionView(self.root, history=lambda: [])
        report = mixed_case()
        view.display(report)
        self.root.update()
        self.assertEqual(view.map_mode.get(), "Pipeline")
        for key in BOXES:
            self.assertEqual(len(view.flow.find_withtag("stage_" + key)), 3)
        view.inspect_component("compare")
        self.root.update()
        self.assertIn("no observation", view.detail.get("1.0", "end"))
        view.inspect_component("native")
        self.assertIn("Unresolved clause", view.detail.get("1.0", "end"))
        view.close()

    def test_panel_persists_valid_policy_and_rejects_invalid_entry(self):
        import moc_auto_sleep as service
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, ANPM_AUTO_SLEEP="on"):
            panel = SleepControls(self.root, Path(temp), service)
            panel.pack()
            self.root.update()
            panel.vars["mode"].set("manual")
            panel.vars["window_start"].set("23:45")
            panel.vars["window_end"].set("04:05")
            panel.save_policy()
            self.assertEqual(service.policy(temp)["window_end"], "04:05")
            self.assertEqual(service.policy(temp)["mode"], "manual")
            panel.vars["min_changes"].set("-1")
            panel.save_policy()
            self.assertIn("positive", panel.feedback["text"])
            self.assertGreater(service.policy(temp)["min_changes"], 0)
            with patch.object(service, "request") as request:
                panel.now.invoke()
                request.assert_called_once_with(Path(temp))
            folder = Path(temp) / service.DIRECTORY
            with service._transaction(folder) as state:
                state["running"] = {"id":"retry-job", "manual":True, "executing":False, "events":{}}
                state["retry_at"] = service.time.time() + 3600
                state["last_error"] = "An earlier cycle failed"
                service._write(folder / "state.json", state)
            with patch.object(service, "_kick"):
                panel.refresh()
                self.assertEqual(panel.now["text"], "Retry sleep now")
                self.assertEqual(str(panel.now["state"]), "normal")
                panel.now.invoke()
                self.assertEqual(service.status(temp)["phase"], "ready")
                self.assertEqual(str(panel.now["state"]), "disabled")
            panel.stop_polling()
