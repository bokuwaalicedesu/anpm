from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import struct
import unittest
from tempfile import TemporaryDirectory

from moc_context_links import contract_id
from moc_event_scope import key, pack, select_key, SELECTOR
from moc_event_updates import admit_delta
from moc_packed_index import PackedIndex
from moc_race_native_store import session, measure_resident
from moc_ram import RamAdmissions, encode
from test_event_scope import MODEL


class SessionOwnedIndex(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.store = RamAdmissions(self.path)
        self.store.admit(key(), pack(MODEL), {"source": "test"})
        self.store.admit(select_key(), list(SELECTOR), {"source":"test"})
        self.prompt = "Who won the race? Elin finished first and Noor came second."

    def test_native_pins_one_generation_for_parallel_requests(self):
        reader = session(self.store)
        with ThreadPoolExecutor(4) as workers:
            replies = list(workers.map(reader.ask, 24*[self.prompt]))
        self.assertEqual({x["native_backend"] for x in replies}, {"cpp-event-v1"})
        self.assertEqual({x["answer"] for x in replies}, {"Elin"})
        stats = measure_resident(self.store)
        self.assertEqual((stats["builds"],stats["requests"],stats["records"]), (1,24,2))
        self.assertEqual(stats["index_bytes"], PackedIndex(self.store).measure()["native_requested_bytes"])

    def test_observes_teacher_commit_from_different_store(self):
        reader = session(self.store)
        prompt = self.prompt.replace("Who won the race", "Which entrant prevailed")
        self.assertIsNone(reader.ask(prompt))
        background = RamAdmissions(self.path)
        added = admit_delta(background, {"q":{"which entrant prevailed":[1,"event"]}},
                            {"teacher_request_id":"test", "proof":"test"})
        answer = reader.ask(prompt)
        self.assertEqual(answer["used_language_extensions"],[added])
        self.assertEqual(answer["answer"], "Elin")
        self.assertEqual(reader.measure()["builds"], 2)
        for item in (self.path/"context-links").glob("*.acl"):
            if bytes.fromhex(added) in item.read_bytes():
                item.unlink()
                break
        self.assertIsNone(reader.ask(prompt))
        self.assertEqual(reader.ask(self.prompt)["answer"], "Elin")
        self.assertEqual(reader.measure()["builds"], 3)

    def test_unpublished_placements_and_missing_selector_defer(self):
        reader = session(self.store)
        self.assertEqual(reader.ask(self.prompt)["answer"], "Elin")
        (self.path/(contract_id(select_key())+".apm")).unlink()
        self.assertIsNone(reader.ask(self.prompt))
        self.assertEqual(reader.measure()["reader_available"],0)

    def test_legacy_numeric_graph_residency_matches_comparison(self):
        # A previous expression format uses fixed-width integers for wires.
        contract = {"domain":"test", "operation":"legacy"}
        fields = (encode(contract),b"",b"{}",struct.pack("<I",2)+bytes([0,1,4]),struct.pack("<II",0,1))
        header=struct.pack("<8s5I",b"ANPMram1",*(len(f) for f in fields))
        body=header+b"".join(fields)
        (self.path/(contract_id(contract)+".apm")).write_bytes(body+hashlib.sha256(body).digest())
        native=session(self.store)
        self.assertEqual(native.ask(self.prompt)["answer"],"Elin")
        self.assertEqual(native.measure()["index_bytes"], PackedIndex(self.store).measure()["native_requested_bytes"])
