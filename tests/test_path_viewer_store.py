import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from path_viewer_store import PathStore


class PathStoreTests(unittest.TestCase):
    def test_demo_distinguishes_hit_and_fallback(self):
        store = PathStore()
        store.demo()
        run, = store.snapshot()["runs"]
        self.assertEqual((run["source"], run["status"]), ("fixture", "finished"))
        tokens = [e for e in run["events"] if e["kind"] == "token"]
        self.assertEqual([e["route"] for e in tokens], ["anpm"] * 5 + ["inkling"] * 5)
        self.assertEqual(tokens[4]["piece"], " ")
        self.assertTrue(all("position" not in e for e in tokens))
        self.assertEqual(len(run["edges"]), len(tokens))
        self.assertTrue(run["nodes"][-1]["terminal"])
        self.assertEqual(run["nodes"][-1]["finish_reason"], run["finish_reason"])

    def test_live_visible_text_cannot_imply_tokens_or_graph(self):
        store = PathStore()
        rid = store.start("Live", "What day is today?", "live")
        store.record(rid, {"kind": "route", "route": "inkling"})
        store.record(rid, {"kind": "text", "text": "Thursday"})
        store.record(rid, {"kind": "finish", "reason": "limit"})
        run, = store.snapshot()["runs"]
        self.assertEqual((run["answer"], run["nodes"], run["edges"]), ("Thursday", [], []))
        self.assertFalse(any(e["kind"] == "token" for e in run["events"]))

    def test_reject_bad_events_without_changes(self):
        store = PathStore()
        rid = store.start("Recorded", "", "replay")
        store.record(rid, {"kind": "node", "node_id": "root", "resume": "prefix"})
        before = store.snapshot()
        for bad in (
            {"kind": "node", "node_id": "root", "terminal": True},
            {"kind": "token", "route": "anpm", "token_id": True},
            {"kind": "edge", "from_id": "root", "to_id": "missing", "token_id": 0},
            {"kind": "token", "from_id": "root", "to_id": "root", "token_id": 0, "route": "anpm"},
        ):
            with self.assertRaises(ValueError):
                store.record(rid, bad)
            self.assertEqual(store.snapshot(), before)

    def test_limit_reserves_room_to_close(self):
        store = PathStore(max_runs=1, max_events=1)
        rid = store.start("Live", "", "live")
        store.record(rid, {"kind": "route", "route": "inkling"})
        with self.assertRaises(ValueError):
            store.record(rid, {"kind": "text", "text": "over limit"})
        with self.assertRaises(ValueError):
            store.start("Other", "", "live")
        store.record(rid, {"kind": "error", "reason": "event limit"})
        with self.assertRaises(ValueError):
            store.record(rid, {"kind": "finish", "reason": "stop"})
        new_id = store.start("Other", "", "live")
        self.assertEqual([r["id"] for r in store.snapshot()["runs"]], [new_id])

    def test_conditional_snapshot_and_single_run(self):
        store = PathStore()
        first = store.snapshot()
        self.assertIsNone(store.snapshot(if_revision=first["revision"]))
        rid = store.start("Live", "", "live")
        second = store.snapshot(if_revision=first["revision"])
        self.assertEqual(store.get(rid), second["runs"][0])
        store.get(rid)["events"].append("external mutation")
        self.assertEqual(store.get(rid)["events"], [])

    def test_import_is_atomic_and_source_is_distinct(self):
        store = PathStore()
        initial = store.snapshot()
        with self.assertRaises(ValueError):
            store.import_trace("Invalid", "", [{"kind": "text", "text": "no finish reason"}])
        self.assertEqual(store.snapshot(), initial)
        store.import_trace("Saved", "", [{"kind": "finish", "reason": "length"}])
        run, = store.snapshot()["runs"]
        self.assertEqual(run["source"], "import")

    def test_runs_and_snapshots_are_isolated(self):
        store = PathStore()
        store.demo()
        live = store.start("Live", "", "live")
        store.record(live, {"kind": "node", "node_id": "n0", "label": "Other root"})
        state = store.snapshot()
        self.assertEqual(state["runs"][0]["nodes"][0]["label"], "Date prompt")
        state["runs"][1]["nodes"].clear()
        self.assertEqual(store.snapshot()["runs"][1]["nodes"][0]["label"], "Other root")


if __name__ == "__main__":
    unittest.main()
