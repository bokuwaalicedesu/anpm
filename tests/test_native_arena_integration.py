"""Exercise native preparation and the published desktop boundary on isolated ANPM stores."""
from copy import deepcopy
from fractions import Fraction
import gc
from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import weakref

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from moc_client import ask_moc
from moc_context_links import ACTIVE_NAME, inventory, publish_active
from moc_dendrite_numeric import discover_numeric
from moc_memory import export_records
from moc_native_arena import NativeArena, NativeRangeError, ResidentPlans, library_path
from moc_numeric_desktop import AMOUNT_EXAMPLE, EXAMPLE, evaluate, sections
from moc_ram import RamAdmissions


@unittest.skipUnless(library_path().is_file(), "Build the C++ numerical arena in WSL")
class NativeArenaIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = ROOT / "docs/experiments/2026-12-07-ram-pathways/learned-graph.json"
        cls.records = {r.contract["operation"]: r for r in export_records(fixture)}

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = RamAdmissions(Path(temp.name))

    def admit(self, op):
        row = self.records[op]
        self.store.admit(row.contract, row.program, row.provenance, graph=row.graph)

    def admit_all(self):
        for op in self.records:
            self.admit(op)
        discover_numeric(self.store)

    def digests(self):
        return {p.relative_to(self.store.path): sha256(p.read_bytes()).hexdigest()
                for p in self.store.path.rglob("*") if p.is_file()}

    def test_normal_entry_reuses_plan_and_uses_actual_binding_of_each_slot(self):
        self.admit_all()
        loss, gain = sections(AMOUNT_EXAMPLE)
        prompt = " || ".join([gain, gain.replace("200 litres", "310 litres"),
                              loss.replace("200 litres", "310 litres"), loss])
        before = self.digests()
        with patch.dict(os.environ, {"ANPM_NUMERIC_BACKEND": "auto"}), patch("moc_client.native_control") as teacher:
            for warm in (False, True):
                result = ask_moc(prompt, admissions_path=self.store, save=False)
                trace = result["context_trace"]
                self.assertEqual(result["route"], "moc")
                self.assertEqual(trace["numeric_backend"], "C++ arena")
                self.assertEqual(trace["prepared_plan_hit"], warm)
                self.assertEqual(result["answer"], "1. 220 litres\n2. 341 litres\n3. 31 litres\n4. 20 litres")
                self.assertCountEqual([w["value"] for w in trace["numeric_transfers"]], ["31", "20"])
            teacher.assert_not_called()
        self.assertEqual(before, self.digests())

    def test_revoked_or_inplace_corrupt_manifest_disables_cached_transfer(self):
        self.admit_all()
        questions = sections(AMOUNT_EXAMPLE)

        def run():
            result = evaluate(questions, self.store, backend="native")
            self.assertEqual(result["numeric_backend"], "C++ arena")
            self.assertEqual(result["answer"], "1. 20 litres\n2. 220 litres")
            return result["numeric_transfers"]

        self.assertTrue(run())
        publish_active(self.store.path, [])
        self.assertEqual(run(), [])
        discover_numeric(self.store)
        self.assertTrue(run())
        # This write leaves the directory revision unchanged.
        manifest = self.store.path / "context-links" / ACTIVE_NAME
        data = bytearray(manifest.read_bytes())
        data[-1] ^= 1
        manifest.write_bytes(data)
        self.assertEqual(run(), [])

    def test_same_plan_survives_arena_growth_in_another_slab(self):
        self.admit_all()
        donor, target = (self.records[k] for k in ("increased_final", "amount_lost"))
        arena = NativeArena()
        b = dict(base="200", rate="10", unit="litres")
        parts = [(b, r.contract, r.graph) for r in (donor, target)]
        plan = arena.prepare(parts, inventory(self.store.path)[0])
        prior = plan.run([b, b])
        for version in range(64):
            contract = dict(donor.contract, test_revision=version)
            arena.add(contract, donor.graph)
        self.assertGreater(arena.stats()["nodes"], 256)
        self.assertEqual(plan.run([b, b]), prior)
        # The second request has no source result for its rate and executes locally.
        mismatched = plan.run([b, dict(b, rate="12.5")])
        self.assertEqual(mismatched[1]["value"], Fraction(25))
        self.assertEqual(mismatched[1]["reused"], [])
        added = self.records["remaining"]
        next_plan = arena.prepare([parts[0], (b, added.contract, added.graph)], inventory(self.store.path)[0])
        self.assertEqual([v["value"] for v in next_plan.run([b, b])], [Fraction(220), Fraction(180)])
        self.assertEqual(plan.run([b, b]), prior)

    def test_plan_keeps_packed_graph_identity_without_pinning_decoded_nodes(self):
        class Graph(dict):
            pass

        row = self.records["amount_lost"]
        bindings = dict(base=200, rate=10, unit="litres")
        resident = ResidentPlans()

        def run(graph):
            return resident.execute([(bindings, row.contract, graph)], [])

        graph = Graph(deepcopy(row.graph))
        ref = weakref.ref(graph)
        first, hit = run(graph)
        self.assertFalse(hit)
        del graph
        gc.collect()
        self.assertIsNone(ref())
        self.assertEqual(run(deepcopy(row.graph)), (first, True))

        # Same contract and result, but changed operand order gives a distinct
        # graph and plan. A non-equivalent rewrite must still fail on a warm cache.
        changed = deepcopy(row.graph)
        final = changed["nodes"][changed["output"]]
        self.assertEqual(final["op"], "multiply")
        final["inputs"].reverse()
        second, hit = run(changed)
        self.assertFalse(hit)
        self.assertEqual(second[0]["value"], first[0]["value"])
        self.assertNotEqual(second[0]["executed_nodes"], first[0]["executed_nodes"])
        final["op"] = "subtract"
        with self.assertRaises(ValueError):
            run(changed)
        self.assertEqual(run(row.graph), (first, True))

    def test_range_fallback_keeps_request_in_anpm_and_preserves_exact_answers(self):
        self.admit("increased_final")
        loss = self.records["amount_lost"]
        graph = deepcopy(loss.graph)
        # Scale and unscale the loss in an algebraically equivalent synthetic fixture.
        # All bindings are in the normal prompt grammar. One exact intermediate exceeds int64.
        constant = next(i for i,n in enumerate(graph["nodes"]) if n.get("value") == "100")
        output = graph["output"]
        for op in ["multiply"] * 7 + ["divide"] * 7:
            graph["nodes"].append(dict(op=op, inputs=[output, constant]))
            output = len(graph["nodes"]) - 1
        graph["output"] = output
        provenance = dict(loss.provenance, teacher_request_id="range-regression-fixture")
        self.store.admit(loss.contract, [n["op"] for n in graph["nodes"]], provenance, graph=graph)
        questions = [q.replace("200 litres", "9000000 litres") for q in sections(AMOUNT_EXAMPLE)]
        expected = evaluate(questions, self.store, backend="python")
        with self.assertRaises(NativeRangeError):
            evaluate(questions, self.store, backend="native")
        with patch.dict(os.environ, {"ANPM_NUMERIC_BACKEND": "auto"}), patch("moc_client.native_control") as teacher:
            result = ask_moc(" || ".join(questions), admissions_path=self.store, save=False)
            teacher.assert_not_called()
        self.assertEqual(result["answer"], expected["answer"])
        self.assertEqual(result["answer"], "1. 900000 litres\n2. 9900000 litres")
        self.assertEqual(result["context_trace"]["numeric_backend"], "Python reference")
        self.assertTrue(result["context_trace"]["backend_reason"])


if __name__ == "__main__":
    unittest.main()
