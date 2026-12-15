"""RAM routing, durable admission boundaries and expression-graph inspection in WSL."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import gc
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import Admissions, RamAdmissions, admission_store
from moc_ram import Packed
from moc_memory import Record, Projection
from moc_memory_desktop import MemoryView

CONTEXT = {"domain": "percentage_change", "operation": "amount_lost"}
GRAPH = {"schema": "anpm.expression-dag.v1", "nodes": [
    {"op": "base", "inputs": []}, {"op": "rate", "inputs": []},
    {"op": "constant", "inputs": [], "value": "100"},
    {"op": "divide", "inputs": [1, 2]}, {"op": "multiply", "inputs": [0, 3]}], "output": 4}
PROGRAM = [n["op"] for n in GRAPH["nodes"]]
EVIDENCE = {"teacher_request_id": "test-01", "teacher_equation": "320 * 15 / 100"}


def race_worker(directory, result, other):
    store = RamAdmissions(directory)
    other.wait(timeout=20)
    result.put(store.admit(CONTEXT, PROGRAM, {"pid": os.getpid()}, graph=GRAPH))


class RamAdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Other desktop tests can leave Tk reference cycles after their windows close.
        # Finalize them on this thread before the concurrency checks create workers.
        gc.collect()

    def test_hit_is_ram_only_and_changes_to_returned_data_are_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            store = RamAdmissions(d)
            before = store.measure()
            store.admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
            with patch.object(Packed, "read", side_effect=AssertionError("disk read on a hit")):
                self.assertEqual(store.lookup_execution(CONTEXT)["graph"], GRAPH)
                store.lookup_execution(CONTEXT)["graph"]["nodes"].clear()
                self.assertEqual(store.lookup_execution(CONTEXT)["graph"], GRAPH)
            m = store.measure()
            self.assertGreater(m["resident_bytes"], before["resident_bytes"])
            self.assertEqual(m["resident_bytes"], sum(m["breakdown"].values()))
            self.assertEqual((m["graph_nodes"], m["graph_edges"]), (5, 4))
            self.assertEqual(m["checkpoint_records"], 1)
            record, = store.records()
            self.assertEqual(record, dict(contract=CONTEXT, program=PROGRAM, provenance=EVIDENCE, graph=GRAPH))
            restored = RamAdmissions(d)
            self.assertEqual(restored.records(), [record])
            self.assertEqual(restored.admit(CONTEXT, PROGRAM, {"new": 1}, graph=GRAPH), EVIDENCE)
            with self.assertRaisesRegex(ValueError, "conflicting"):
                restored.admit(CONTEXT, ["different"], EVIDENCE)
            node = Record(**record)
            g = Projection([node])
            self.assertIn((node.key+"/0", node.key+"/4", "Operand 1"), g.edges)
            self.assertIn((node.key+"/3", node.key+"/4", "Operand 2"), g.edges)
            self.assertFalse(any(relation == "Next step" for _, _, relation in g.edges))

    def test_committed_metadata_is_cold_and_audit_reads_never_pin_it(self):
        from moc_context_links import contract_id
        evidence = dict(EVIDENCE, proof=True, teacher_answer_sha256="a"*64)
        with tempfile.TemporaryDirectory() as directory:
            store = RamAdmissions(directory, sync_policy="manual")
            store.admit(CONTEXT, PROGRAM, evidence, graph=GRAPH)
            self.assertEqual(store.metadata_residency(CONTEXT), "pending")
            self.assertGreater(store.measure()["breakdown"]["provenance"], 0)
            store.flush()
            digest = contract_id(CONTEXT)
            for store in (store, RamAdmissions(directory)):
                self.assertEqual(store.metadata_residency(CONTEXT), "checkpoint")
                before = store.measure()
                self.assertEqual(before["contract_id_payload_bytes"], 32)
                for field in ("contract", "provenance"):
                    self.assertEqual(before["breakdown"][field], 0)
                with patch.object(Packed, "read", side_effect=AssertionError("unexpected full read")), \
                        patch("moc_ram.evidence_fields", side_effect=AssertionError("decoded receipt")):
                    hot = store.lookup_execution(CONTEXT)
                    self.assertIs(hot["numeric_qualified"], True)
                    self.assertEqual(store.lookup_execution_id(digest), hot)
                    viewed = store.lookup_id(digest, include_evidence=False)
                    self.assertEqual(viewed, dict(graph=GRAPH, program=PROGRAM, contract=CONTEXT, provenance={}))
                    self.assertEqual(store.snapshot(include_evidence=False)[0], [viewed])
                self.assertEqual(store.lookup(CONTEXT)["provenance"], evidence)
                self.assertEqual(store.inspect_packed(CONTEXT).public()["provenance"], evidence)
                self.assertEqual(store.measure()["resident_bytes"], before["resident_bytes"])

    def test_snapshot_can_read_checkpoints_copied_into_a_live_empty_store(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/"source"
            destination = Path(temp)/"destination"
            destination.mkdir()
            RamAdmissions(source).admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
            checkpoint, = source.glob("*.apm")
            code = """
from pathlib import Path
from shutil import copyfile
import sys
from moc_ram import RamAdmissions
file, destination = map(Path, sys.argv[1:])
store = RamAdmissions(destination)
assert not (destination/".admit.lock").exists()
copyfile(file, destination/file.name)
rows, _ = store.snapshot(include_evidence=False)
assert len(rows) == 1 and rows[0]["provenance"] == {}
assert (destination/".admit.lock").is_file()
"""
            subprocess.run([sys.executable, "-c", code, str(checkpoint), str(destination)], check=True,
                           timeout=5, env={**os.environ, "PYTHONPATH": str(ROOT/"scripts")})

    def test_concurrent_readers_cannot_observe_rolled_back_rename(self):
        from moc_ram import fsync_dir
        with tempfile.TemporaryDirectory() as directory:
            writer = RamAdmissions(directory)
            readers = [RamAdmissions(directory) for _ in range(3)]
            renamed, rollback = threading.Event(), threading.Event()
            started = [threading.Event() for _ in readers]
            def hold_then_fail(path):
                if not renamed.is_set():
                    renamed.set()
                    if not rollback.wait(5):
                        raise AssertionError("writer timed out")
                    raise OSError("rollback fixture")
                fsync_dir(path)
            def read(i, query):
                started[i].set()
                return query()
            lookups = (lambda: readers[0].lookup_execution(CONTEXT),
                       lambda: readers[1].records(),
                       lambda: readers[2].inspect_packed(CONTEXT))
            with patch("moc_ram.fsync_dir", side_effect=hold_then_fail), ThreadPoolExecutor(4) as pool:
                writing = pool.submit(writer.admit, CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
                try:
                    self.assertTrue(renamed.wait(5))
                    futures = [pool.submit(read, i, query) for i, query in enumerate(lookups)]
                    for event in started:
                        self.assertTrue(event.wait(5))
                    for future in futures:
                        with self.assertRaises(TimeoutError):
                            future.result(timeout=0.02)
                finally:
                    rollback.set()
                with self.assertRaisesRegex(OSError, "rollback fixture"):
                    writing.result(timeout=5)
                self.assertEqual([future.result(timeout=5) for future in futures], [None, [], None])
                for reader in readers:
                    self.assertEqual(reader.measure()["resident_records"], 0)

    def test_oversized_records_spill_and_read_back_without_retention(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "sub/checkpoints"
            store = RamAdmissions(d, budget_bytes=1, sync_policy="manual")
            self.assertFalse(d.exists())
            store.admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
            m = store.measure()
            self.assertEqual((m["resident_records"], m["checkpoint_records"], m["pending_records"]), (0, 1, 0))
            self.assertEqual(store.lookup(CONTEXT)["program"], PROGRAM)
            self.assertEqual(store.measure()["resident_records"], 0)

    def test_manual_and_batched_checkpoints(self):
        for policy in ("batch", "manual"):
            with self.subTest(policy=policy), tempfile.TemporaryDirectory() as d:
                store = RamAdmissions(d, sync_policy=policy, batch_size=2)
                store.admit({"domain":"a"}, ["a"], {})
                self.assertIsNone(RamAdmissions(d).lookup({"domain":"a"}))
                store.admit({"domain":"b"}, ["b"], {})
                self.assertEqual(store.measure()["pending_records"], 0 if policy == "batch" else 2)
                store.flush()
                self.assertEqual(len(RamAdmissions(d).records()), 2)

    def test_acknowledged_admission_survives_immediate_process_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, "-c",
                            "import sys, os; from moc_ram import RamAdmissions; "
                            "RamAdmissions(sys.argv[1]).admit({'domain':'a'}, ['p'], {'test':1}); os._exit(0)", tmp],
                           check=True, env={**os.environ, "PYTHONPATH":str(ROOT / "scripts")})
            self.assertEqual(RamAdmissions(tmp).lookup({"domain":"a"})["program"], ["p"])
            file, = Path(tmp).glob("*.apm")
            file.write_bytes(file.read_bytes()[:-1])
            restored = RamAdmissions(tmp)
            with self.assertRaisesRegex(ValueError, "checksum"):
                restored.lookup({"domain":"a"})

    def test_corruption_isolated_and_checkpoint_bytes_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            import moc_client
            import moc_percentage
            import moc_teacher_graph
            prompt = "A tank held 240 litres and then lost 15 percent. How many litres were lost?"
            contract = dict(moc_percentage.contract(moc_percentage.bind(prompt)), policy=moc_teacher_graph.POLICY,
                            graph_schema=moc_teacher_graph.SCHEMA)
            memory = RamAdmissions(d)
            memory.admit(contract, PROGRAM, EVIDENCE, graph=GRAPH)
            memory.admit({"domain":"healthy"}, ["p"], {})
            healthy, damaged = None, None
            for file in Path(d).glob("*.apm"):
                if Packed.read(file, bytes.fromhex(file.stem)).public()["contract"] == contract:
                    damaged = file
                else:
                    healthy = file
            original = damaged.read_bytes()[:30]
            damaged.write_bytes(original)
            restored = RamAdmissions(d)
            self.assertEqual(restored.lookup({"domain":"healthy"})["program"], ["p"])
            with self.assertRaisesRegex(ValueError, "checksum"):
                restored.lookup(contract)
            with self.assertRaisesRegex(ValueError, "checksum"):
                restored.admit(contract, PROGRAM, EVIDENCE, graph=GRAPH)
            self.assertEqual(damaged.read_bytes(), original)
            self.assertTrue(healthy.exists())
            self.assertEqual(len(restored.records()), 1)
            self.assertIn(damaged.name, restored.measure()["checkpoint_errors"])
            ordinary = {"id":"fixture", "answer":"36 litres", "prompt_rows":5, "decode_rows":1,
                        "finish_reason":"eos", "engine_timings":{}}
            with patch.object(moc_client, "native_control", return_value=ordinary) as teacher:
                run = moc_client.ask_moc(prompt, admissions_path=restored, save=False)
            teacher.assert_called_once()
            self.assertEqual(run["route"], "inkling")
            self.assertEqual(run["answer"], "36 litres")
            self.assertEqual(run["admission"]["decision"], "unavailable")
            self.assertEqual(damaged.read_bytes(), original)

    def test_cold_start_respects_the_budget_without_opening_every_payload(self):
        with tempfile.TemporaryDirectory() as d:
            writer = RamAdmissions(d)
            for i in range(5):
                writer.admit({"domain": str(i)}, ["p"], {"example": "x"*1000})
            with patch.object(Packed, "read", side_effect=AssertionError("oversized payload opened on startup")):
                cold = RamAdmissions(d, budget_bytes=10)
                self.assertEqual(cold.measure()["resident_records"], 0)
            self.assertEqual(cold.lookup({"domain":"3"})["program"], ["p"])

    def test_failed_write_is_not_admitted_and_retry_succeeds(self):
        with tempfile.TemporaryDirectory() as d:
            store = RamAdmissions(d)
            with patch("moc_ram.os.fsync", side_effect=OSError("fixture")), self.assertRaises(OSError):
                store.admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
            self.assertIsNone(store.lookup(CONTEXT))
            self.assertEqual(list(Path(d).glob(".writing-*")), [])
            store.admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
            self.assertEqual(store.lookup(CONTEXT)["graph"], GRAPH)

    def test_concurrent_processes_preserve_one_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = multiprocessing.get_context("fork")
            results, gate = ctx.Queue(), ctx.Barrier(3)
            children = [ctx.Process(target=race_worker, args=(tmp, results, gate)) for _ in range(2)]
            for child in children:
                child.start()
            gate.wait(timeout=20)
            for child in children:
                child.join(20)
                self.assertEqual(child.exitcode, 0)
            self.assertEqual(results.get(timeout=3), results.get(timeout=3))
            self.assertEqual(len(RamAdmissions(tmp).records()), 1)
            results.close()

    def test_per_operation_precedes_concept_and_global_policies(self):
        rules = {"roots":{"percentage_change":"manual"},
                 "operations":{"percentage_change.amount_lost":"batch"}}
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {
                "ANPM_CHECKPOINT_DIR": d, "ANPM_SYNC_RULES": json.dumps(rules), "ANPM_SYNC_BATCH":"2"}):
            os.environ.pop("ANPM_MOC_ADMISSIONS", None)
            store = admission_store()
            store.admit({"domain":"another"}, ["p"], {})
            store.admit({**CONTEXT, "operation":"remaining"}, ["p"], {})
            store.admit({**CONTEXT, "bank":"a"}, ["p"], {})
            self.assertEqual(store.measure()["checkpoint_records"], 1)
            store.admit({**CONTEXT, "bank":"b"}, ["p"], {})
            m = store.measure()
            self.assertEqual((m["checkpoint_records"], m["pending_records"]), (3, 1))
            self.assertEqual(m["operation_policies"], rules["operations"])
            store.flush()
            self.assertEqual(store.measure()["checkpoint_records"], 4)

    def test_graceful_exit_flushes_and_forced_exit_only_recovers_commits(self):
        for suffix, count in (("", 1), ("; os._exit(0)", 0), ("; s.flush(); os._exit(0)", 1)):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as d:
                subprocess.run([sys.executable, "-c",
                    "import os,sys; from moc_ram import RamAdmissions; "
                    "s=RamAdmissions(sys.argv[1],sync_policy='manual'); s.admit({'domain':'q'},['p'],{})" + suffix, d],
                    check=True, env={**os.environ, "PYTHONPATH":str(ROOT / "scripts")})
                self.assertEqual(len(RamAdmissions(d).records()), count)

    def test_failed_eviction_and_post_rename_sync_can_be_retried(self):
        for policy in ("always", "manual"):
            with self.subTest(policy=policy), tempfile.TemporaryDirectory() as d:
                store = RamAdmissions(d, budget_bytes=1, sync_policy=policy)
                # Fail the directory sync after rename, permit rollback's second sync.
                with patch("moc_ram.fsync_dir", side_effect=[OSError("fixture"), None]), self.assertRaises(OSError):
                    store.admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
                self.assertIsNone(store.lookup(CONTEXT))
                store.admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH)
                self.assertEqual(store.measure()["resident_records"], 0)
                self.assertEqual(RamAdmissions(d).lookup(CONTEXT)["graph"], GRAPH)

    def test_legacy_recovery_is_non_destructive(self):
        with tempfile.TemporaryDirectory() as d, patch("moc_admission.STATE", Path(d)), patch.dict(os.environ):
            for key in ("ANPM_MOC_ADMISSIONS", "ANPM_CHECKPOINT_DIR"):
                os.environ.pop(key, None)
            file = Path(d)/"calendar-admissions.sqlite3"
            old = Admissions(file)
            old.admit({"domain":"calendar"}, ["p"], EVIDENCE)
            before = file.read_bytes()
            current = admission_store()
            self.assertEqual(current.lookup({"domain":"calendar"})["provenance"], EVIDENCE)
            self.assertEqual(file.read_bytes(), before)
            self.assertEqual(current.measure()["checkpoint_records"], 1)

    @unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg or X display required")
    def test_live_ui_measures_the_same_store_used_by_a_worker(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"ANPM_CHECKPOINT_DIR": d}):
            os.environ.pop("ANPM_MOC_ADMISSIONS", None)
            store = admission_store()
            root = tk.Tk()
            self.addCleanup(root.destroy)
            root.withdraw()
            view = MemoryView(root, Path(d))
            th = threading.Thread(target=lambda: admission_store().admit(CONTEXT, PROGRAM, EVIDENCE, graph=GRAPH))
            th.start()
            th.join()
            view.show()
            self.assertIs(view.store, store)
            self.assertEqual(view.footprint["resident_bytes"], store.measure()["resident_bytes"])
            self.assertIn("Pathway RAM", view.counts.cget("text"))
            self.assertIn("SSD checkpoints", view.memory_fields.get("1.0", "end"))
            rec, = view.projection.records
            view.select(rec.key + "/4")
            self.assertIn("#0 base, #3 divide", view.details.get("1.0", "end"))
            self.assertIn("Graph result", view.details.get("1.0", "end"))
            storage = view.fields.get("1.0", "end")
            self.assertIn("3 bytes for node 4 and its operand references", storage)
            self.assertIn("Operation code\n0x06   multiply", storage)
            self.assertIn("Ordered operand bytes\n00 03", storage)
            self.assertNotIn('"inputs"', storage)
