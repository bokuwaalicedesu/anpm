"""A sleep change represents a durable publication, including when admission uses a delayed SSD policy."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_auto_sleep as sleep
import moc_context_links as links
from moc_ram import RamAdmissions


class LearningSleepHooks(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.enterContext(patch.dict(os.environ, ANPM_AUTO_SLEEP="on"))
        sleep.configure(self.path, mode="manual")

    def test_flush_and_repeat_after_restart(self):
        store = RamAdmissions(self.path, sync_policy="manual")
        contract = {"domain": "fixture", "operation": "weekday"}
        store.admit(contract, ["weekday"], {})
        self.assertEqual(sleep.status(self.path)["pending"], 0)
        store.flush()
        self.assertEqual(sleep.status(self.path)["pending"], 1)
        RamAdmissions(self.path).admit(contract, ["weekday"], {})
        sleep.resume(self.path)
        self.assertEqual(sleep.status(self.path)["pending"], 1)

    def test_committed_claim_index_recovers_after_restart_and_stays_outside_packed_selection(self):
        import moc_learning_events as events
        from moc_sleep_cycle import run_cycle
        from moc_sleep_generation import source_identity

        RamAdmissions(self.path).admit({"domain": "calendar", "reference": "today"}, ["weekday"], {})
        before = source_identity(self.path)
        target = self.path / "teaching-v1/claims/fixture/index.bin"
        target.parent.mkdir(parents=True)
        events.before_commit(self.path)
        target.write_bytes(b"validated domain binding")
        sleep.resume(self.path)  # Commit completed before its publisher could send the notice.
        events.committed(self.path, "Binding admitted", target)
        sleep.resume(self.path)
        self.assertEqual(sleep.status(self.path)["pending"], 2)  # one .apm and one index
        self.assertEqual(source_identity(self.path), before)
        self.assertEqual(run_cycle(self.path)["pathways"], 1)
        self.assertEqual(target.read_bytes(), b"validated domain binding")
        staged = target.with_suffix(".tmp")
        staged.write_bytes(b"second verified binding")
        sleep.resume(self.path)
        self.assertEqual(sleep.status(self.path)["pending"], 2)
        staged.replace(target)
        events.committed(self.path, "Binding promoted", target)
        sleep.resume(self.path)
        self.assertEqual(sleep.status(self.path)["pending"], 3)
        self.assertEqual(source_identity(self.path), before)

    def test_dendrite_and_topology_are_two_distinct_durable_changes(self):
        args = (self.path, {"operation": "oven"}, "convert", {"operation": "temperature"}, "celsius", "fahrenheit")
        edge = links.remember(*args)
        links.remember(*args)
        self.assertEqual(sleep.status(self.path)["pending"], 1)
        links.publish_active(self.path, [edge])
        links.publish_active(self.path, [edge])
        self.assertEqual(sleep.status(self.path)["pending"], 2)
        sleep.resume(self.path)
        self.assertEqual(sleep.status(self.path)["pending"], 2)
