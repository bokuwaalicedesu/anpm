"""The desktop only marshals native requests and displays the returned evidence."""
import datetime as dt
from functools import partial
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from unittest import TestCase, skipUnless
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_desktop import CompositionView, NativeConversation, native_desktop_request


class NativeDesktopTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Path(directory.name) / "store"
        self.store.mkdir()

    def test_native_conversation_history_and_reset(self):
        state = NativeConversation()
        history = self.store.parent / "history.jsonl"
        params = dict(admissions_path=self.store, history_path=history, conversation=state,
                      offline=True, grounded=True, semantic_mode="off")
        seen = []
        with patch("moc_client.ask_moc", side_effect=AssertionError("Python engine called")):
            first = native_desktop_request("I have 6 stones.", on_event=seen.append, **params)
            second = native_desktop_request("How many stones do I have?", **params)
        self.assertEqual(state.turn, 2)
        self.assertEqual(first["conversation"]["id"], second["conversation"]["id"])
        self.assertIn("6 stones", second["answer"])
        self.assertEqual(len(history.read_text().splitlines()), 2)
        old_scene = state.scene_context()
        self.assertTrue(state.remember_render(old_scene, self.store))
        state.reset()
        self.assertFalse(state.remember_render(old_scene, self.store))
        third = native_desktop_request("How many stones do I have?", save=False, **params)
        self.assertNotEqual(first["conversation"]["id"], third["conversation"]["id"])
        self.assertTrue(third["conversation"]["clarification"])
        self.assertEqual(len(history.read_text().splitlines()), 2)

    def test_engine_validation_and_events_with_missing_model(self):
        history = self.store.parent / "history.jsonl"
        params = dict(admissions_path=self.store, history_path=history,
                      semantic_mode="shadow", semantic_model=self.store / "unavailable.lsm",
                      save=False, offline=True, grounded=True)
        seen = []
        with self.assertRaisesRegex(ValueError, "positive integer"):
            native_desktop_request("Test.", general_max_tokens=0, **params)
        with self.assertRaisesRegex(ValueError, "either"):
            native_desktop_request("Test.", instant="2026-01-01", desktop_clock="2026-12-15", **params)
        run = native_desktop_request("Who won the race? Iris finished first and Will came second.",
                                     on_event=seen.append, instant=dt.datetime.now(dt.timezone.utc), **params)
        self.assertEqual(run["semantic"]["decision"], "backend_failure")
        self.assertTrue(any(e.get("stage", {}).get("name") == "semantic" for e in seen))
        self.assertFalse(history.exists())

    @skipUnless(os.environ.get("DISPLAY"), "Requires WSLg or X")
    def test_native_shortcuts_and_session_trace(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        with patch.dict(os.environ, {"ANPM_SEMANTIC_MODE": "off", "ANPM_CHECKPOINT_DIR": str(self.store),
                                     "ANPM_MOC_HISTORY": str(self.store.parent / "history.jsonl")}):
            ui = CompositionView(root, client=partial(native_desktop_request, offline=True),
                                 history=lambda: [], scene_store=self.store)
            self.assertTrue(ui._render_prompt("Make it blue."))
            self.assertTrue(ui._render_prompt("Please generate an image of a lake."))
            self.assertFalse(ui._render_prompt("Create a table of results."))
            self.assertEqual(ui.semantic_mode.get(), "off")
            ui.semantic_mode.set("shadow")
            ui.explain_semantic_mode()
            self.assertIn("Shadow", ui.status.cget("text"))
            ui.set_prompt("I have 6 stones.")
            ui.submit(False)
            deadline = time.monotonic() + 8
            while ui.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(.01)
            self.assertFalse(ui.busy)
            self.assertEqual(ui.conversation.turn, 1)
            ui.reset_conversation()
            self.assertEqual(ui.conversation.turn, 0)
            details = {"mode": "shadow", "decision": "unmatched", "graph": {"mentions": [
                {"begin": 0, "end": 3, "text": "Lee", "label": "ACTOR", "confidence": .99},
                {"begin": 13, "end": 18, "text": "first", "label": "PLACE1", "confidence": .97}],
                "relations": [{"from": 0, "to": 1, "label": "placed", "confidence": .98}]}}
            ui.display(dict(id="fixture", prompt="Lee finished first.", answer="Compared", route="moc",
                            stages=[dict(name="semantic", status="unmatched", details=details)], semantic=details))
            view = ui.detail.get("1.0", "end")
            self.assertIn("comparison only", view)
            self.assertIn("Lee", view)
            self.assertIn("1 → 2", view)
            details.update(fast_path=True, plan={"steps": [{"outcome": "known"}]},
                           graph={"mentions": [dict(actor="Lee", predicate="finished first", scope="final",
                                                     basis="official")]})
            ui.display(dict(id="reader", prompt="Lee finished first.", answer="Compared", route="moc",
                            stages=[dict(name="semantic", status="execute", details=details)], semantic=details))
            self.assertIn("verified reader", ui.detail.get("1.0", "end"))

    @skipUnless(os.environ.get("ANPM_TEST_SEMANTIC_MODEL"), "Set a locally trained study bundle")
    def test_real_offline_semantic_turn_and_price_basis(self):
        state = NativeConversation()
        opts = dict(admissions_path=self.store, conversation=state, offline=True, grounded=True,
                    semantic_mode="assist", semantic_model=os.environ["ANPM_TEST_SEMANTIC_MODEL"], save=False)
        first = native_desktop_request(
            "I paid $46 for three pins and two shirts. The pins cost $2. How much was each shirt?", **opts)
        self.assertEqual(first["semantic"]["decision"], "clarify")
        self.assertTrue(first["conversation_state"].get("semantic_context"))
        self.assertEqual(first["semantic"]["forwards"], 1)
        reply = native_desktop_request("Each pin.", **opts)
        self.assertEqual(reply["semantic"]["decision"], "missing_capability")  # Isolated empty store
        self.assertEqual(reply["semantic"]["graph"]["basis"], "unit")
        self.assertEqual(reply["semantic"]["loads"], 0)
        self.assertEqual(state.turn, 2)
