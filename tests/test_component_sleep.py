"""Publication must preserve teacher identity under a warm reader, retries and conflicting writes."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from moc_component_sleep import _commit, _recover_intent
from moc_goods_apps import context, identifier
from moc_goods_sharing import iter_candidates
from moc_ram import Packed, RamAdmissions, encode
from moc_sleep_generation import StaleGeneration, head
from moc_teaching_loop import record_trial


class Publication(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.store = RamAdmissions(self.path)
        self.context = context("economics")
        self.key = bytes.fromhex(identifier("economics"))
        self.program = ["a"*64, "060305000102138802271003000603050001021388022710"]
        self.store.admit(self.context, self.program, {"teacher":"test"})
        record_trial(self.store, domain="goods_app_component", relation=self.key.hex(),
                     source_id=self.program[0], teacher_id="test", checks={"target":True,"control":True})
        self.file = self.path / (self.key.hex()+".apm")
        self.prior = Packed.read(self.file, self.key)
        self.smaller = next(iter_candidates(self.context,self.program))[1]
        self.candidate = self.prior._replace(program=encode(self.smaller))

    def publish(self, candidate):
        return _commit(RamAdmissions(self.path), self.key, self.prior, candidate,
                       {"economics":self.prior}, lambda:None, expected_head=head(self.path))

    def test_hot_reader_and_retry_without_reverting_saved_layout(self):
        old = self.file.read_bytes()
        self.assertEqual(self.store.lookup_execution(self.context)["program"], self.program)
        backup = Path(self.publish(self.candidate))
        self.assertEqual(backup.read_bytes(),old)
        self.assertEqual(self.store.lookup_execution(self.context)["program"],self.smaller)
        self.store.admit(self.context,self.program,{"teacher":"duplicate"})
        self.assertEqual(RamAdmissions(self.path).lookup_execution(self.context)["program"],self.smaller)
        self.assertEqual(self.store.lookup(self.context)["provenance"], {"teacher":"test"})
        with self.assertRaises(StaleGeneration):
            self.publish(self.candidate)
        self.assertEqual(len(list(self.path.glob("*.apm"))),1)

    def test_changed_source_or_proof_cannot_publish(self):
        wrong=self.candidate._replace(program=encode(["b"*64,self.smaller[1]]))
        for candidate in (wrong, self.candidate._replace(provenance=b"another teacher")):
            with self.assertRaises(ValueError):
                self.publish(candidate)
        self.assertEqual(self.file.read_bytes(),self.prior.serialize())

    def test_crash_recovery_requires_matching_installed_checkpoint(self):
        journal=self.path/"prepared.json"
        decision={"contract_id":self.key.hex(),"published":True}
        journal.write_text(json.dumps({"decision":decision,"checkpoint_sha256":sha256(self.candidate.serialize()).hexdigest()}))
        self.assertIsNone(_recover_intent(journal,self.path))
        self.publish(self.candidate)
        self.assertEqual(_recover_intent(journal,self.path),decision)
