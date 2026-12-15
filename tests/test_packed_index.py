"""Execution-index parity, persistence boundary, integrity and concurrent read lifetime."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import gc
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import weakref
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_packed_index import PackedIndex, library_path
from moc_ram import RamAdmissions, encode


@unittest.skipUnless(library_path().is_file(), "Build the packed index with scripts/dev.sh check")
class PackedIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def test_twelve_verified_records_survive_source_release(self):
        corpus = ROOT / "docs/experiments/2026-12-12-cold-evidence/pathways.zip"
        with ZipFile(corpus) as snapshot:
            snapshot.extractall(self.path)
        folder = next(self.path.rglob("*.apm")).parent
        store = RamAdmissions(folder, budget_bytes=1)
        source_ref = weakref.ref(store)
        index = PackedIndex.from_store(store)
        records = store.records()
        expected = {sha256(encode(row["contract"])).hexdigest(): store.lookup_execution(row["contract"])
                    for row in records}
        del store
        gc.collect()
        self.assertIsNone(source_ref())
        self.assertEqual(len(expected), 12)
        stats = index.measure()
        self.assertEqual((stats["records"], stats["directory_bytes"], stats["payload_bytes"]), (12, 480, 143))
        self.assertEqual(stats["native_requested_bytes"], 631)
        self.assertGreaterEqual(stats["native_usable_bytes"], stats["native_requested_bytes"])
        for row in records:
            key = sha256(encode(row["contract"])).hexdigest()
            self.assertEqual(index.lookup_execution(row["contract"]), expected[key])
        keys = list(expected) * 6
        with ThreadPoolExecutor(max_workers=4) as threads:
            self.assertEqual(list(threads.map(index.lookup_execution_id, keys)), [expected[k] for k in keys])
        self.assertEqual(index.batch_probe(b"".join(bytes.fromhex(k) for k in expected) + bytes(32), 3), 36)
        self.assertIsNone(index.lookup_execution({"domain":"unseen"}))
        self.assertIsNone(index.lookup_execution_id("00" * 32))
        self.assertIs(deepcopy(index), index)

    def test_snapshot_of_committed_only_and_legacy_program(self):
        store = RamAdmissions(self.path, sync_policy="manual")
        context = {"domain":"isolated"}
        store.admit(context, ["legacy-op"], {"oracle":"example"})
        before = PackedIndex.from_store(store)
        self.assertEqual(before.measure()["records"], 0)
        self.assertIsNone(before.lookup_execution(context))
        self.assertEqual(store.measure()["pending_records"], 1)
        store.flush()
        after = PackedIndex.from_store(store)
        result = after.lookup_execution(context)
        self.assertEqual(result, store.lookup_execution(context))
        result["program"].clear()
        self.assertEqual(after.lookup_execution(context)["program"], ["legacy-op"])
        self.assertIsNone(before.lookup_execution(context))
        for invalid in (None, "00", "AB" * 32):
            with self.assertRaises(ValueError):
                after.lookup_execution_id(invalid)
        with self.assertRaises(ValueError):
            after.batch_probe(b"short")

    def test_invalid_checkpoint_cannot_publish_snapshot(self):
        store = RamAdmissions(self.path)
        store.admit({"domain":"test"}, ["legacy"], {})
        path, = self.path.glob("*.apm")
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "checksum"):
            PackedIndex.from_store(store)
