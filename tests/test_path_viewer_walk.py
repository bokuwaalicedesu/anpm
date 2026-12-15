import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from path_viewer import walk_capture
from path_viewer_store import PathStore


class RecordedWalkTests(unittest.TestCase):
    def setUp(self):
        self.store = PathStore()

    def capture(self, reason):
        return self.store.import_trace("Date recording", "what day is today", [
            {"kind": "route", "route": "inkling"},
            {"kind": "token", "route": "inkling", "token_id": 220, "piece": " ", "position": 38},
            {"kind": "token", "route": "inkling", "token_id": 42, "position": 39},
            {"kind": "finish", "reason": reason},
        ])

    def test_walk_keeps_ids_positions_and_standalone_space(self):
        run = self.store.get(self.capture("word"))
        replay = self.store.get(walk_capture(self.store, run))
        self.assertEqual(replay["source"], "replay")
        self.assertEqual(len(replay["nodes"]), 3)
        self.assertEqual([(e["token_id"], e["position"]) for e in replay["edges"]], [(220, 38), (42, 39)])
        self.assertEqual(replay["edges"][0]["piece"], " ")
        self.assertNotIn("piece", replay["edges"][1])
        self.assertEqual(replay["nodes"][-1]["finish_reason"], "word")
        self.assertTrue(replay["nodes"][-1]["terminal"])

    def test_budget_end_does_not_make_a_terminal_node(self):
        run = self.store.get(self.capture("limit"))
        replay = self.store.get(walk_capture(self.store, run))
        self.assertFalse(replay["nodes"][-1]["terminal"])
        self.assertEqual(replay["finish_reason"], "limit")

    def test_cannot_walk_an_illustrative_or_mixed_trace_as_a_capture(self):
        run = self.store.get(self.store.demo())
        with self.assertRaises(ValueError):
            walk_capture(self.store, run)
        mixed = self.store.get(self.store.import_trace("Mixed", "", run["events"]))
        with self.assertRaises(ValueError):
            walk_capture(self.store, mixed)
