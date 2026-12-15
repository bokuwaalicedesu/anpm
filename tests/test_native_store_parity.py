"""Parity and native-only verification for Layer 0 (libanpm_store.so)."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import moc_context_links as links
import moc_goods_ir as goods_ir
import moc_goods_sharing as goods_sharing
import moc_graph_codec as graph_codec
import moc_native_store as native_store
import moc_packed_index as packed_index
import moc_ram as ram
import moc_ram_guard as ram_guard


class NativeStoreParityTests(unittest.TestCase):
    def test_libanpm_store_has_zero_python_linkage(self):
        so = native_store.store_library_path()
        self.assertTrue(so.is_file(), f"Missing native library: {so}")
        out = subprocess.check_output(["ldd", str(so)], text=True)
        self.assertNotIn("libpython", out.lower())

    def test_live_store_169_records_and_links_load_natively(self):
        live = Path.home() / ".local" / "state" / "anpm" / "pathways"
        if not live.is_dir():
            self.skipTest("Personal pathway store absent")
        store = ram.RamAdmissions(live, budget_bytes=0)
        records, stats_snap = store.snapshot()
        self.assertGreaterEqual(len(records), 169)
        self.assertEqual(store.checkpoint_errors, {})
        self.assertGreaterEqual(stats_snap["checkpoint_records"], 169)
        link_rows, link_errors = links.inventory(live)
        self.assertGreaterEqual(len(link_rows), 68)
        self.assertEqual(link_errors, [])
        idx = packed_index.PackedIndex.from_store(store)
        stats = idx.measure()
        self.assertEqual(stats["records"], len(records))
        self.assertGreater(stats["native_requested_bytes"], 350_000)

    def test_roundtrip_store_codec_goods_and_ram_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "store"
            store = ram.RamAdmissions(root, budget_bytes=1024 * 1024, sync_policy="always")
            contract = {"domain": "basic_math", "operation": "extend_units", "policy": "typed-component-v1"}
            blob = goods_ir.compile_function("math", "def extend(a, b):\n    return a * b")
            self.assertEqual(goods_ir.expressions(blob, (7, 9), 1), (63,))
            self.assertEqual(goods_ir.check_math("math", blob), {"target": True, "control": True})
            rec = store.admit(contract, ["src1", blob.hex()], {"teacher": "test"})
            self.assertEqual(rec["teacher"], "test")
            reopened = ram.RamAdmissions(root, budget_bytes=1024 * 1024)
            got = reopened.lookup_id(links.contract_id(contract))
            self.assertIsNotNone(got)
            self.assertEqual(got["program"], ["src1", blob.hex()])
            cands = list(goods_sharing.iter_candidates(
                {"domain": "basic_economics", "operation": "exclusive_transaction_levy", "policy": "typed-component-v1"},
                ["a" * 64, goods_ir.compile_function("economics", "def levy(a, b):\n    tax = (a*b + 5000)//10000\n    return tax, a + tax").hex()],
            ))
            self.assertIsInstance(cands, list)
            snap = ram_guard.memory_snapshot()
            self.assertIn("linux", snap)
            graph = {"schema": "anpm.expression-dag.v1", "nodes": [{"op": "base", "inputs": []}], "output": 0}
            h, p = graph_codec.pack_graph(graph, ["base"])
            self.assertEqual(graph_codec.unpack_graph(h, p), graph)


if __name__ == "__main__":
    unittest.main()
