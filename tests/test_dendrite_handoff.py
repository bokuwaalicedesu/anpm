from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_dendrite_handoff import enqueue,resume
from moc_ram import RamAdmissions


class DiscoveryHandoffTests(unittest.TestCase):
    def test_manual_flush_and_restart_recover_admission_before_discovery(self):
        with TemporaryDirectory() as directory:
            store=RamAdmissions(Path(directory),sync_policy="manual")
            c={"domain":"dummy"}
            store.admit(c,["op"],{"source":"fixture"})
            with patch("moc_dendrite_training.discover",return_value={"ok":True}) as spy:
                self.assertTrue(enqueue(store,c).result(timeout=5))
                spy.assert_not_called()
                with patch("moc_dendrite_handoff.resume"):
                    store.flush()
                self.assertTrue(resume(RamAdmissions(directory)).result(timeout=5))
                spy.assert_called_once()
                self.assertFalse(list((Path(directory)/"dendrite-training").glob("*.pending")))

    def test_failed_discovery_keeps_pending_receipt_for_retry(self):
        with TemporaryDirectory() as directory:
            store=RamAdmissions(Path(directory))
            c={"domain":"dummy"}
            store.admit(c,["op"],{"source":"fixture"})
            with patch("moc_dendrite_training.discover",side_effect=OSError("interrupted")):
                with self.assertLogs("moc_dendrite_handoff",level="ERROR"):
                    self.assertFalse(enqueue(store,c).result(timeout=5))
            self.assertEqual(len(list((Path(directory)/"dendrite-training").glob("*.pending"))),1)
            with patch("moc_dendrite_training.discover",return_value={"ok":True}):
                self.assertTrue(resume(store).result(timeout=5))
            self.assertFalse(list((Path(directory)/"dendrite-training").glob("*.pending")))
