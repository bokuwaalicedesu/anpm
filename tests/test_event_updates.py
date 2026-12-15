from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moc_event_scope import SELECTOR, infer, key, pack, select_key
from moc_event_updates import admit_delta, load_model
from moc_ram import RamAdmissions
from test_event_scope import MODEL


class PublishedLanguage(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.store = RamAdmissions(self.path)
        self.store.admit(key(), pack(MODEL), {"source": "test"})
        self.store.admit(select_key(), list(SELECTOR), {"source": "test"})
        self.evidence = {"teacher_request_id": "teacher", "proof": "test-proof"}

    def test_additive_reload_and_grounded_trace(self):
        query = "Who secured the placing? Kim reported first and Ann came second."
        self.assertIsNone(infer(query, self.store))
        reader = self.store.lookup_execution(key())
        first = admit_delta(
            self.store, {"q": {"who secured the placing": [1, "event"]}}, self.evidence
        )
        second = admit_delta(self.store, {"pred": {"reported first": 1}}, self.evidence)
        extra = admit_delta(self.store, {"pred": {"reported second": 2}}, self.evidence)
        reopened = RamAdmissions(self.path)
        reply = infer(query, reopened)
        self.assertEqual(reply["answer"], "Kim")
        self.assertEqual(set(reply["used_language_extensions"]), {first, second})
        self.assertIn(extra, reply["active_language_extensions"])
        self.assertEqual(
            reply["used_language_forms"][second]["pred"], ["reported first"]
        )
        self.assertEqual(reopened.lookup_execution(key()), reader)
        self.assertEqual(
            admit_delta(reopened, {"pred": {"reported first": 1}}, self.evidence),
            second,
        )
        self.assertEqual(len(list(self.path.glob("*.apm"))), 5)
        self.assertIsNone(
            infer(
                query.replace("reported first", "might have reported first"), reopened
            )
        )
        old = infer(
            "Who placed first? Kim finished first and Ann came second.", reopened
        )
        self.assertEqual(old["answer"], "Kim")
        self.assertFalse(old.get("used_language_extensions"))

    def test_lost_edge_retry_and_visibility_from_open_session(self):
        foreground = RamAdmissions(self.path)
        delta = {"q": {"which competitor succeeded": [1, "event"]}}
        query = "Which competitor succeeded? Vera finished first and Otis came second."
        with patch("moc_event_updates.remember", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                admit_delta(self.store, delta, self.evidence)
        self.assertIsNone(infer(query, foreground))
        admit_delta(self.store, delta, self.evidence)
        self.assertEqual(infer(query, foreground)["answer"], "Vera")

    def test_conflicts_and_implicit_combinations(self):
        for d in [
            {"q": {"who placed first": [2, "event"]}},
            {"q": {"who placed first in qualifying": [1, "final"]}},
            {"scopes": {"in the final": "qualifying"}},
            {"pred": {"came second in the final": 1}},
            {"pred": {"came second": True}},
            {"pred": {"came second": 2}},
            {"joins": ["unverified question"]},
        ]:
            with self.assertRaises(ValueError, msg=d):
                admit_delta(self.store, d, self.evidence)
        self.assertEqual(len(list(self.path.glob("*.apm"))), 2)

    def test_concurrent_contradiction_keeps_one_interpretation(self):
        def write(rank):
            try:
                return admit_delta(
                    RamAdmissions(self.path),
                    {"pred": {"made the podium": rank}},
                    self.evidence,
                )
            except ValueError:
                return None

        with ThreadPoolExecutor(2) as pool:
            written = list(pool.map(write, [1, 2]))
        self.assertEqual(sum(x is not None for x in written), 1)
        self.assertIn(load_model(self.store)["pred"]["made the podium"], (1, 2))

    def test_join_depends_on_separate_lesson(self):
        new_q = "who was second"
        admit_delta(self.store, {"q": {new_q: [2, "event"]}}, self.evidence)
        admit_delta(self.store, {"joins": [new_q]}, self.evidence)
        record = infer(
            "Who was second in the final? In the final, Nora finished first and Ezra came second.",
            self.store,
        )
        self.assertEqual(record["answer"], "Ezra")
        self.assertEqual(len(record["used_language_extensions"]), 2)
