"""The learning page reads native observations and never decides or trains."""
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch
import os
import gc
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_learning_cycle_view import LearningCycleView
from path_desktop import Desktop


class Reports:
    def __init__(self):
        self.fail = False
        self.queries = []
        self.events = [
            dict(time="2026-12-15T09:00:00Z", subject="Unit price", prompt="A test prompt", gap="price_basis",
                 decision="promoted", reason="Test evidence", examples=4, elapsed_ms=51.009, calls=1,
                 prompt_positions=120, decode_positions=53, contract_id="cid-1", model_id="m1"),
            dict(time="2026-12-15T08:20:00Z", subject="Distance", prompt="Other test prompt", gap="missing_time",
                 decision="withheld", reason="No duration", examples=0, elapsed_ms=1400.0, calls=2,
                 prompt_positions=185, decode_positions=992, contract_id="", model_id="m2"),
        ]

    def learning_status(self, path):
        self.queries.append(("learning", path))
        if self.fail:
            raise OSError("Snapshot is unavailable")
        return dict(schema="anpm.learning.v2", enabled=True, model_id="test-model", examples=4, model_bytes=8192,
                    training_cost=dict(calls=3, prompt_positions=305, decode_positions=1045),
                    last_update=dict(previous="m0", candidate="m1", decision="promoted",
                                     reason="Test comparison", elapsed_ms=43.1), events=list(self.events))

    def router_status(self, path):
        self.queries.append(("queue", path))
        return dict(pending=3, finished=4, unanswered=1, policy=dict(mode="manual", batch=4, reserve=10))

    def status(self, path):
        self.queries.append(("sleep", path))
        return dict(enabled=True, phase="idle", pending=1, completed_cycles=2, manual_pending=False,
                    last_result=dict(status="kept", selected="current", reason="Unchanged footprint"))


def sync(root, page):
    until = time.monotonic() + 3
    while page._busy and time.monotonic() < until:
        root.update()
        time.sleep(.01)
    root.update()
    if page._busy:
        raise TimeoutError("Learning page did not refresh within 3 s")


@skipUnless(os.environ.get("DISPLAY"), "WSLg/X display required")
class LearningCycleDesktop(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "pathways"
        self.enterContext(patch.dict(os.environ, ANPM_CHECKPOINT_DIR=str(self.path), ANPM_AUTO_SLEEP="off",
                                    ANPM_ROUTER_TEACHING="off", ANPM_TEACHER_ADAPTER="disconnected"))
        gc.collect()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.service = Reports()

    def page(self):
        page = LearningCycleView(self.root, self.path, open_sleep=None, open_queue=None, service=self.service)
        page.show()
        sync(self.root, page)
        return page

    def test_reads_filters_and_preserves_selection_after_refresh(self):
        page = self.page()
        self.assertEqual(len(self.service.queries), 3)
        self.assertTrue(all(path == self.path for _, path in self.service.queries))
        self.assertEqual(page.metrics["Teacher work"][0]["text"], "3 calls")
        self.assertEqual(page.metrics["Semantic model"][0]["text"], "test-model")
        self.assertIn("8 KiB", page.model.get("1.0", "end"))
        self.assertIn("Test comparison", page.model.get("1.0", "end"))
        self.assertIn("Unchanged footprint", page.sleep.get("1.0", "end"))
        self.assertIn("cid-1", page.details.get("1.0", "end"))
        page.filter.set("Withheld")
        page._fill()
        self.assertEqual(len(page.table.get_children()), 1)
        self.assertIn("No duration", page.details.get("1.0", "end"))
        self.service.events.insert(0, dict(subject="One more", decision="withheld"))
        page.refresh()
        sync(self.root, page)
        self.assertEqual(page.table.selection(), ("2",))
        self.assertIn("No duration", page.details.get("1.0", "end"))
        page.hide()
        page.refresh()
        self.assertEqual(len(self.service.queries), 6)
        self.assertIsNone(page._timer)

    def test_empty_and_unavailable_are_distinct(self):
        self.service.events.clear()
        page = self.page()
        self.assertIn("Reviewed lessons", page.empty["text"])
        self.service.fail = True
        page.refresh()
        sync(self.root, page)
        self.assertIn("Snapshot is unavailable", page.issue["text"])
        self.assertEqual(page.metrics["Teacher work"][0]["text"], "— calls")
        self.assertEqual(page.metrics["Teaching queue"][0]["text"], "3 pending")
        self.assertEqual(page.metrics["Consolidation"][0]["text"], "Idle")
        self.assertIn("unavailable", page.empty["text"])

    def test_desktop_routes_and_assist_default(self):
        os.environ.pop("ANPM_SEMANTIC_MODE", None)
        app = Desktop(self.root, history=lambda: [])
        self.assertEqual(app.composition.semantic_mode.get(), "assist")
        self.assertEqual(tuple(app.composition.semantic_switch["values"]), ("off", "shadow", "assist"))
        app.learning.service = self.service
        app.nav["Learning"].invoke()
        sync(self.root, app.learning)
        self.assertEqual(app.current_page, "Learning")
        self.assertEqual(app.learning.path, app.store.path)
        app._show_training(app.training.router_teaching)
        self.assertFalse(app.learning._visible)
        self.assertEqual(app.training.tabs.select(), str(app.training.router_teaching))
        app._show_training(app.training.consolidation)
        self.assertEqual(app.training.tabs.select(), str(app.training.consolidation))
