"""Isolated native maintenance ownership and direct Training-page controls."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from moc_desktop_maintenance import Maintenance, configure, policy, status
from moc_ram import RamAdmissions


class DesktopMaintenance(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.store = folder / "store"
        self.enterContext(patch.dict(os.environ, ANPM_CHECKPOINT_DIR=str(self.store),
                                    ANPM_AUTO_SLEEP="on", ANPM_ROUTER_TEACHING="manual",
                                    ANPM_TEACHER_ADAPTER="disconnected"))
        configure(self.store, mode="manual")

    def test_scheduling_and_store_hooks_are_native(self):
        store = RamAdmissions(self.store)
        worker = Maintenance(store)
        self.addCleanup(worker.close)
        with patch("moc_ram.committed", side_effect=AssertionError("Legacy hook")) as legacy:
            store.admit(dict(domain="example", operation="count"), ["count"], {})
            legacy.assert_not_called()
        self.assertEqual(policy(self.store)["mode"], "manual")
        self.assertEqual(status(self.store)["pending"], 1)
        self.assertEqual(worker.status()["router"], "manual")

    def test_renderer_child_and_text_share_native_journal_without_starting_workers(self):
        import moc_router_cycle as router
        import moc_learning_events as events
        self.enterContext(patch.dict(os.environ, ANPM_DESKTOP_NATIVE_QUEUE="1", ANPM_ROUTER_TEACHING="on"))
        self.enterContext(patch("moc_router_cycle._save", side_effect=AssertionError("Legacy writer")))
        self.enterContext(patch("moc_router_cycle.subprocess.Popen", side_effect=AssertionError("Legacy worker")))
        self.enterContext(patch("moc_auto_sleep.resume", side_effect=AssertionError("Legacy scheduler")))
        events.resume_after_startup(self.store)
        self.assertFalse(router._launch(self.store))
        scene = dict(mode="anpm-enabled", engine_route="inkling", teacher_request_id="img",
                     request_id="test-img", finish_reason="eos", prompt_positions=10, decode_positions=4)
        lesson = dict(decision="admitted", teacher_request_id="img", graph_id="1" * 64,
                      original_png_sha256="2" * 64, reconstructed_png_sha256="2" * 64)
        args = dict(prompt="Paint a sphere.", inference=scene, learning=lesson,
                    teacher_program=b"fixture", candidate_ids=["1" * 64, "2" * 64])
        queued = router.enqueue_scene(self.store, **args)
        self.assertEqual(queued["decision"], "queued")
        self.assertEqual(router.enqueue_scene(self.store, **args)["decision"], "duplicate")
        self.assertEqual(router.enqueue_scene(self.store, **{**args, "inference": dict(scene, mode="inkling-only")})["decision"],
                         "skipped")
        run = dict(id="test-text", route="inkling", mode="anpm-enabled", variant="text",
                   native=dict(id="text", answer="Which item?", finish_reason="eos", route="inkling",
                               prompt_rows=5, decode_rows=2, teacher_adapter="native", teacher_provider="Fixture"))
        self.assertEqual(router.enqueue_text(self.store, prompt="Which one?", run=run)["decision"], "queued")
        review = dict(kind="scene", variant="preservation", prompt="Leave the sphere unchanged.",
                      teacher_id="kept", teacher_finish="eos", teacher_provider="Fixture",
                      request_id="edit", binding={}, conversation_id="chat",
                      parent_scene=dict(revision=dict(revision_id="a" * 64, conversation_id="chat")),
                      child_revision=dict(parent="a" * 64, revision_id="b" * 64,
                                          conversation_id="chat", request_id="edit"),
                      role_check=dict(teacher_id="check", teacher_finish="eos", teacher_provider="Fixture"))
        self.assertEqual(router._enqueue(self.store, review, True)["decision"], "queued")
        with self.assertRaises(ValueError):
            router._enqueue(self.store, dict(review, conversation_id="other"), True)
        files = list((self.store / "router-teaching-v1/pending").glob("*.json"))
        self.assertEqual(len(files), 3)
        by_id = {row["teacher_id"]: row for row in (json.loads(p.read_bytes()) for p in files)}
        self.assertEqual(by_id["img"]["candidate_ids"], ["2" * 64])
        self.assertTrue(by_id["img"]["qualified"])
        self.assertEqual(by_id["kept"]["role_check"]["teacher_id"], "check")
        self.assertEqual(by_id["text"]["kind"], "request")
        with patch.dict(os.environ, ANPM_ROUTER_TEACHING="off"):
            self.assertEqual(router.enqueue_scene(self.store, **args)["decision"], "disabled")

    @unittest.skipUnless(os.environ.get("DISPLAY"), "Needs WSLg or X")
    def test_root_destroy_releases_owner_and_controls_use_cpp(self):
        from path_desktop import Desktop
        root = tk.Tk()
        root.withdraw()
        try:
            with patch("moc_admission.resume_after_startup", side_effect=AssertionError("Legacy sleep")), \
                 patch("moc_router_cycle.resume", side_effect=AssertionError("Legacy teacher")), \
                 patch("moc_router_cycle.status", side_effect=AssertionError("Legacy status")):
                app = Desktop(root, history=lambda: [])
                controls = app.training.consolidation
                self.assertEqual(controls.backend().policy(self.store)["mode"], "manual")
                app.training.router_teaching.refresh()
                self.assertIn("C++ maintenance", app.training.router_teaching.detail.get("1.0", "end"))
                self.assertTrue(app.maintenance.handle.value)
        finally:
            root.destroy()
        self.assertFalse(app.maintenance.handle.value)
        restarted = Maintenance(app.store)
        self.addCleanup(restarted.close)
        self.assertTrue(restarted.handle.value)
