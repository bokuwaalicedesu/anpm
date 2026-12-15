"""Linux generation lifecycle, cross-process leases and interrupted publication."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tarfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_sleep_generation as gen
from moc_ram import RamAdmissions
from moc_sleep import load_roots, pack
from moc_ram_guard import LowMemoryError


class Generations(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(gen.benchmark_workspace())
        self.path = self.tmp / "pathways"
        self.store = RamAdmissions(self.path)
        self.contract = {"root": "fixture", "operation": "one"}
        self.store.admit(self.contract, ["observed-one"], {"teacher": "fixture"})
        self.source = gen.source_identity(self.path)
        self.blob = pack(load_roots(self.path), {})[0]

    def receipt(self, run):
        return dict(
            source=self.source,
            arena_sha256=sha256(self.blob).hexdigest(),
            heldout_cases=3,
            heldout_passed=3,
            regressions=0,
            baseline_resident_bytes=100,
            candidate_resident_bytes=90,
            candidate_p95_us=11.5,
            limit_p95_us=12.0,
            fixture="synthetic admission gates for lifecycle testing",
            run=run,
        )

    def publish(self, run):
        return gen.stage_benchmark(
            self.path,
            self.blob,
            source=self.source,
            expected_head=gen.head(self.path),
            qualification=self.receipt(run),
        )

    def child(self, script, *args):
        return subprocess.Popen(
            [sys.executable, "-c", script, str(self.path), *map(str, args)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ, PYTHONPATH=str(ROOT / "scripts")),
        )

    def test_noop_atomic_versions_rollback_and_cas(self):
        self.assertEqual(gen.head(self.path), gen.START)
        with gen.pin(self.path) as g:
            self.assertIsNone(g)
        self.assertFalse((self.path / gen.DIRECTORY).exists())
        g1 = self.publish(1)
        h1 = gen.head(self.path)
        self.assertEqual(g1, self.publish(1))
        self.assertEqual(gen.head(self.path), h1)
        g2 = self.publish(2)
        with self.assertRaises(gen.StaleGeneration):
            gen.rollback(self.path, expected_head=h1)
        self.assertEqual(gen.rollback(self.path, expected_head=gen.head(self.path))["active"], g1)
        self.assertEqual(gen.rollback(self.path, expected_head=gen.head(self.path))["active"], g2)
        with self.assertRaises(gen.StaleGeneration):
            gen.stage_benchmark(
                self.path, self.blob, source=self.source, expected_head=h1, qualification=self.receipt(3)
            )

    def test_valid_native_layout_cannot_change_a_canonical_program(self):
        other = RamAdmissions(self.tmp / "different-store")
        other.admit(self.contract, ["changed-answer"], {"teacher": "fixture"})
        self.blob = pack(load_roots(other.path), {})[0]
        with self.assertRaisesRegex(ValueError, "changes a logical node"):
            self.publish("changed program")
        self.assertEqual(gen.head(self.path), gen.START)

    def _new_layouts(self):
        from moc_sleep import discover

        path = self.tmp / "frozen"
        path.mkdir()
        seed = ROOT / "docs/experiments/2026-12-12-direct-consolidation/serving-seed.tar.gz"
        with tarfile.open(seed) as archive:
            archive.extractall(path, filter="data")
        roots = load_roots(path)
        groups = discover(roots)
        local = pack(roots, {})[0]
        shared = pack(roots, groups, list(groups))[0]
        nested = pack(roots, groups, list(groups), nested=True)[0]
        return path, gen.source_identity(path), local, shared, nested

    def _measured(self, source, local, shared):
        receipt = self.receipt("test")
        del receipt["fixture"]
        return dict(
            receipt,
            selection_policy=gen.SELECTION_POLICY,
            source=source,
            arena_sha256=sha256(shared).hexdigest(),
            baseline_arena_sha256=sha256(local).hexdigest(),
            baseline_packed_bytes=len(local),
            candidate_packed_bytes=len(shared),
            baseline_resident_bytes=500,
            candidate_resident_bytes=500000,
        )

    def test_packed_bytes_compared_to_the_current_same_source_incumbent(self):
        path, source, local, shared, nested = self._new_layouts()
        q = self._measured(source, local, shared)
        for forged in (
            {"baseline_packed_bytes": len(local) + 1},
            {"candidate_packed_bytes": 1},
            {"baseline_arena_sha256": "a" * 64},
        ):
            with self.subTest(forged=forged), self.assertRaisesRegex(ValueError, "actual images"):
                gen.publish(path, shared, source=source, expected_head=gen.START, qualification=q | forged)
        self.assertEqual(gen.head(path), gen.START)
        first = gen.publish(path, shared, source=source, expected_head=gen.START, qualification=q)
        self.assertEqual(gen.incumbent_image(path, source, gen.head(path)), shared)
        self.assertEqual(
            gen.publish(path, shared, source=source, expected_head=gen.head(path), qualification=q), first
        )
        stale = self._measured(source, local, nested)
        with self.assertRaisesRegex(ValueError, "actual images"):
            gen.publish(path, nested, source=source, expected_head=gen.head(path), qualification=stale)
        updated = self._measured(source, shared, nested)
        for key in ("baseline_resident_bytes", "candidate_resident_bytes"):
            del updated[key]
        gen.publish(path, nested, source=source, expected_head=gen.head(path), qualification=updated)
        with self.assertRaisesRegex(ValueError, "strictly smaller"):
            gen.publish(
                path,
                shared,
                source=source,
                expected_head=gen.head(path),
                qualification=self._measured(source, nested, shared),
            )
        with self.assertRaisesRegex(ValueError, "strictly smaller"):
            gen.publish(
                path,
                nested,
                source=source,
                expected_head=gen.head(path),
                qualification=self._measured(source, nested, nested),
            )
        self.assertEqual(gen.rollback(path, expected_head=gen.head(path))["active"], first)
        RamAdmissions(path).admit({"operation": "test-stale-source"}, ["new"], {})
        next_source = gen.source_identity(path)
        self.assertEqual(
            gen.incumbent_image(path, next_source, gen.head(path)), pack(load_roots(path), {})[0]
        )

    def test_legacy_generation_readable_after_upgrade_but_ineligible_for_new_publication(self):
        path, source, local, shared, nested = self._new_layouts()
        q = self.receipt("historical")
        q.update(source=source, arena_sha256=sha256(shared).hexdigest())
        del q["fixture"]
        folder = path / gen.DIRECTORY
        with gen._lock(folder, True, initialize=True):
            for name in ("evidence", "arenas"):
                (folder / name).mkdir()
            key = sha256(gen.encode(q)).hexdigest()
            gen._write(folder / "arenas" / (key + ".arena"), shared)
            gen._write(folder / "evidence" / (key + ".json"), gen.encode(q))
            gen._switch(folder, gen.START, key)
        with gen.pin(path) as g:
            self.assertEqual(g.read(), shared)
        gen.publish(
            path,
            nested,
            source=source,
            expected_head=gen.head(path),
            qualification=self._measured(source, shared, nested),
        )
        self.assertEqual(gen.rollback(path, expected_head=gen.head(path))["active"], key)
        with self.assertRaisesRegex(ValueError, "strictly smaller"):
            gen.publish(path, shared, source=source, expected_head=gen.head(path), qualification=q)

    def test_benchmark_staging_only_in_an_explicitly_disposable_workspace(self):
        q = self.receipt("test")
        with TemporaryDirectory() as other, self.assertRaisesRegex(ValueError, "benchmark workspace"):
            gen.stage_benchmark(
                other, self.blob, source=self.source, expected_head=gen.START, qualification=q
            )
        with self.assertRaisesRegex(ValueError, "strictly smaller"):
            gen.publish(self.path, self.blob, source=self.source, expected_head=gen.START, qualification=q)

    def test_holdout_packed_size_time_and_ram_floor_gates(self):
        path, source, local, shared, _ = self._new_layouts()
        valid = self._measured(source, local, shared)
        for change in (
            {"heldout_passed": 2},
            {"regressions": 1},
            {"candidate_packed_bytes": len(local)},
            {"candidate_p95_us": 13},
            {"candidate_p95_us": float("nan")},
            {"heldout_passed": True},
            {"source": "a" * 64},
            {"arena_sha256": "0" * 64},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                gen.publish(
                    path,
                    shared,
                    source=source,
                    expected_head=gen.START,
                    qualification={**valid, **change},
                )
        with (
            patch("moc_ram_guard.require_headroom", side_effect=LowMemoryError("10% reserve")),
            self.assertRaises(LowMemoryError),
        ):
            gen.publish(path, shared, source=source, expected_head=gen.START, qualification=valid)
        self.assertEqual(gen.head(path), gen.START)
        self.assertFalse((path / gen.DIRECTORY).exists())

    def test_pin_across_process_refuses_reclamation_until_reader_drains(self):
        old = self.publish(1)
        child = self.child("""import sys
from moc_sleep_generation import pin
with pin(sys.argv[1]) as image:
    print(image.id,flush=True)
    input()
    print(image.read().hex(),flush=True)
""")
        try:
            self.assertEqual(child.stdout.readline().strip(), old)
            g2 = self.publish(2)
            g3 = self.publish(3)
            self.assertEqual(gen.collect(self.path), {"removed": [], "leased": [old]})
            out, err = child.communicate(input="done\n", timeout=10)
            self.assertEqual(child.returncode, 0, err)
            self.assertEqual(out.strip(), self.blob.hex())
            self.assertEqual(gen.collect(self.path), {"removed": [old], "leased": []})
            self.assertEqual(gen.head(self.path)["active"], g3)
            self.assertEqual(gen.rollback(self.path, expected_head=gen.head(self.path))["active"], g2)
            self.assertTrue((self.path / gen.DIRECTORY / "evidence" / (old + ".json")).is_file())
            self.assertEqual(self.source, gen.source_identity(self.path))
        finally:
            child.kill()
            child.communicate()

    def test_crash_before_or_after_head_switch_recovers_an_entire_image(self):
        old = self.publish(1)
        for point in ("before", "after"):
            child = self.child(
                """import json,os,sys
import moc_sleep_generation as g
point=sys.argv[2]
original=g._switch
def stop(*args):
    if point=='after': original(*args)
    os._exit(71)
g._switch=stop
g.stage_benchmark(sys.argv[1],bytes.fromhex(sys.argv[4]),source=sys.argv[3],
          expected_head=g.head(sys.argv[1]),qualification=json.loads(sys.argv[5]))
""",
                point,
                self.source,
                self.blob.hex(),
                json.dumps(self.receipt(point)),
            )
            out, err = child.communicate(timeout=20)
            self.assertEqual(child.returncode, 71, err)
            with gen.pin(self.path) as recovered:
                self.assertEqual(recovered.read(), self.blob)
                self.assertEqual(recovered.id == old, point == "before")
            reclaimed = gen.collect(self.path)
            self.assertEqual(len(reclaimed["removed"]), int(point == "before"))
        self.assertEqual(gen.rollback(self.path, expected_head=gen.head(self.path))["active"], old)

    def test_learning_before_commit_and_during_publication(self):
        self.publish(1)
        c2 = {"root": "fixture", "operation": "two"}
        before = gen.head(self.path)
        self.store.admit(c2, ["two"], {"teacher": "new lesson"})
        with self.assertRaises(gen.StaleGeneration):
            self.publish(2)
        self.assertEqual(gen.head(self.path), before)
        self.source = gen.source_identity(self.path)
        self.blob = pack(load_roots(self.path), {})[0]
        entered = threading.Event()
        finished = threading.Event()
        real = gen._switch
        c3 = {"root": "fixture", "operation": "concurrent"}

        def learn():
            entered.wait(5)
            self.store.admit(c3, ["three"], {"teacher": "during publication"})
            finished.set()

        thread = threading.Thread(target=learn)
        thread.start()

        def slow_switch(*args):
            entered.set()
            self.assertFalse(finished.wait(0.08))
            return real(*args)

        try:
            with patch.object(gen, "_switch", side_effect=slow_switch):
                self.publish(3)
        finally:
            entered.set()
            thread.join(5)
        self.assertTrue(finished.is_set())
        self.assertEqual(RamAdmissions(self.path).lookup_execution(c3)["program"], ["three"])
        with gen.serving_store(self.store) as selected:
            self.assertIs(selected, self.store)
            self.assertEqual(selected.lookup_execution(c2)["program"], ["two"])

    def test_public_request_follows_future_publication_and_honors_control(self):
        from moc_client import ask_moc

        def select(prompt, store, *args):
            return store

        with (
            patch.dict(os.environ, ANPM_SLEEP_GENERATIONS="auto"),
            patch("moc_client._engine"),
            patch("moc_client._ask_resident", side_effect=select),
        ):
            self.assertIs(ask_moc("inspect", admissions_path=self.store), self.store)
            self.publish(1)
            with patch("moc_sleep_dispatch.DirectStore") as adapter:
                self.assertIs(ask_moc("inspect", admissions_path=self.store), adapter.return_value)
                with patch.dict(os.environ, ANPM_SLEEP_GENERATIONS="off"):
                    self.assertIs(ask_moc("inspect", admissions_path=self.store), self.store)
                gen.rollback(self.path, expected_head=gen.head(self.path))
                self.assertIs(ask_moc("inspect", admissions_path=self.store), self.store)

    def test_cache_reuse_stale_binding_and_corrupt_image_use_canonical(self):
        # A test adapter isolates cache behavior; the separate integration study uses the native reader.
        self.publish(1)
        with patch("moc_sleep_dispatch.DirectStore") as maker:
            with gen.serving_store(self.store) as one, gen.serving_store(self.store) as two:
                self.assertIs(one, two)
                self.assertIsNot(two, self.store)
            self.assertEqual(maker.call_count, 1)
            phr = self.path / "phrase-lessons-v1"
            phr.mkdir()
            (phr / "bindings.bin").write_bytes(b"new binding")
            with gen.serving_store(self.store) as stale:
                self.assertIs(stale, self.store)
            (phr / "bindings.bin").unlink()
            with gen.pin(self.path) as image:
                image.path.write_bytes(b"damaged")
            with gen.serving_store(self.store) as damaged:
                self.assertIs(damaged, self.store)
                self.assertIn("Corrupt generation", self.store.sleep_generation_error)
            gen.rollback(self.path, expected_head=gen.head(self.path))
            with gen.serving_store(self.store) as disabled:
                self.assertIs(disabled, self.store)
            self.assertEqual(maker.call_count, 1)

    def test_cli_publication_refuses_unqualified_fixture_or_unrelated_evidence(self):
        from contextlib import redirect_stderr
        from io import StringIO

        top = self.tmp
        primary = top / "results.json"
        primary.write_bytes(b"primary")
        decision = top / "decision.json"
        baseline = top / "baseline.json"
        baseline.write_text(json.dumps(dict(source=self.source, head=gen.head(self.path))))
        arena = top / "image.arena"
        arena.write_bytes(self.blob)
        base = {
            "eligible": True,
            "fixture": False,
            "primary_report_sha256": sha256(primary.read_bytes()).hexdigest(),
            "selected_arena_sha256": sha256(self.blob).hexdigest(),
            "publication_qualification": self.receipt("lifecycle"),
        }
        argv = [
            "publish",
            "--store",
            str(self.path),
            "--baseline",
            str(baseline),
            "--report",
            str(decision),
            "--primary",
            str(primary),
            "--arena",
            str(arena),
        ]
        for override in (
            {"eligible": False},
            {"fixture": True},
            {"primary_report_sha256": "b" * 64},
            {"selected_arena_sha256": "c" * 64},
            {},
        ):
            decision.write_text(json.dumps(base | override))
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                gen.main(argv)
        self.assertEqual(gen.head(self.path), gen.START)

    def test_manual_publish_replays_independent_cycle_with_the_inspected_baseline(self):
        from contextlib import redirect_stdout
        from io import StringIO

        path, source, flat, shared, _ = self._new_layouts()
        primary = self.tmp / "results.json"
        decision = self.tmp / "decision.json"
        baseline = self.tmp / "baseline.json"
        arena = self.tmp / "candidate.arena"
        arena.write_bytes(shared)
        checksum = sha256(shared).hexdigest()
        primary.write_text("{}")
        baseline.write_text(json.dumps(dict(source=source, head=gen.START)))
        decision.write_text(
            json.dumps(
                dict(
                    eligible=True,
                    fixture=False,
                    selected_arena_sha256=checksum,
                    primary_report_sha256=sha256(primary.read_bytes()).hexdigest(),
                    publication_qualification=self._measured(source, flat, shared),
                )
            )
        )
        new_head = dict(active="c" * 64, previous=None, revision=1)
        with patch(
            "moc_sleep_cycle.run_cycle", return_value=dict(published=True, head_after=new_head)
        ) as replay:
            with redirect_stdout(StringIO()) as output:
                gen.main(
                    [
                        "publish",
                        "--report",
                        str(decision),
                        "--primary",
                        str(primary),
                        "--baseline",
                        str(baseline),
                        "--arena",
                        str(arena),
                        "--store",
                        str(path),
                    ]
                )
        args, kwargs = replay.call_args
        self.assertEqual(args, (path,))
        self.assertEqual(kwargs["qualification_dir"], self.tmp)
        self.assertEqual(kwargs["expected_source"], source)
        self.assertEqual(kwargs["expected_head"], gen.START)
        self.assertEqual(kwargs["expected_arena"], checksum)
        self.assertEqual(json.loads(output.getvalue())["head"], new_head)

    def test_retirement_only_for_a_qualified_release_policy(self):
        q = {**self.receipt(1), "release_checkpointed": True}
        gen.stage_benchmark(
            self.path, self.blob, source=self.source, expected_head=gen.START, qualification=q
        )
        with patch("moc_sleep_dispatch.DirectStore") as maker:
            for _ in range(2):
                with gen.serving_store(self.store) as active:
                    self.assertIs(active, maker.return_value)
            maker.return_value.release_covered.assert_called_once_with(self.blob)
        self.assertEqual(
            RamAdmissions(self.path).lookup_execution(self.contract)["program"], ["observed-one"]
        )


if __name__ == "__main__":
    unittest.main()
