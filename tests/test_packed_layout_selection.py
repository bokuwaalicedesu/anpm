"""Production sleep policy tests. Timings and sizes here are controlled fixtures."""

from contextlib import ExitStack
from hashlib import sha256
import json
import os
import runpy
import shutil
import tarfile
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import moc_packed_benchmark as benchmark
from moc_packed_selection import qualified_slot, ranked_challengers, select_layout
from moc_ram import RamAdmissions
from moc_sleep import load_roots, pack
from moc_sleep_generation import DIRECTORY, SELECTION_POLICY, benchmark_workspace, head, source_identity


def row(name, size, p95=100, **extra):
    return (
        dict(
            id="direct:" + name,
            layout=name,
            arm="direct",
            packed_bytes=size,
            public_p95_us=p95,
            preflight_passed=True,
            sealed_passed=True,
        )
        | extra
    )


class PackedLayoutTests(unittest.TestCase):
    def test_rank_uses_complete_image_size_and_public_latency(self):
        incumbent = row("local", 100)
        discounted = row("shared", 90, 110, accounted_resident_bytes=10**9, pss_bounds=[10**9, 10**9])
        rows = [
            incumbent,
            row("less", 89, 120),
            row("even", 100, 20),
            row("known-bad", 1, sealed_passed=False),
            row("wrong-root", 2, preflight_passed=False),
            row("expanded", 3, arm="expanded"),
            row("absent-time", 4, None),
            row("oversized", 110, 10),
            discounted,
        ]
        self.assertEqual(ranked_challengers(rows, incumbent["id"], 110), [discounted])
        self.assertIs(select_layout(rows, incumbent["id"], 99), incumbent)
        self.assertEqual(
            select_layout([incumbent, discounted, row("tie", 90, 100)], incumbent["id"], 110)["layout"], "tie"
        )

    def test_immutable_slots_distinguish_source_policy_runtime_and_serving_head(self):
        slot = qualified_slot(Path("/proof"), "source", dict(active=None, revision=0), "runtime")
        self.assertEqual(slot, Path("/proof/source") / SELECTION_POLICY / "head-0-canonical/runtime")
        self.assertNotEqual(
            slot, qualified_slot(Path("/proof"), "source", dict(active="other", revision=4), "runtime")
        )

    def test_desktop_auto_benchmarks_stale_generation_after_learning(self):
        capture = runpy.run_path(str(ROOT / "scripts/qualify-sleep-deployment.py"))["capture_serving_head"]
        with benchmark_workspace() as temp:
            live, cloned = temp / "live", temp / "copy"
            live.mkdir()
            with tarfile.open(benchmark.REFERENCE / "serving-seed.tar.gz") as archive:
                archive.extractall(live, filter="data")
            original = source_identity(live)
            arena = pack(load_roots(live), {})[0]
            active_id = benchmark.fixture(live, arena, original)
            RamAdmissions(live).admit({"operation": "new-test-contract"}, ["example"], {"teacher": "fixture"})
            current = source_identity(live)
            self.assertNotEqual(original, current)
            shutil.copytree(live, cloned, ignore=shutil.ignore_patterns(DIRECTORY))
            mode = capture(live, cloned / DIRECTORY, head(live), current)
            self.assertEqual(mode, "growing")
            with patch.dict(
                os.environ,
                {"ANPM_AUTO_SLEEP": "off", "ANPM_PHRASE_LEARNING": "on", "ANPM_NUMERIC_BACKEND": "auto"},
            ):
                profile = benchmark.profile(cloned, mode)
            self.assertEqual(profile["generation_mode"], "auto")
            self.assertEqual(profile["serving_head"], head(live))
            self.assertEqual(profile["consulted_generation"], active_id)
            self.assertIsNone(profile["arena_sha256"])
            self.assertEqual(profile["teacher_positions"], 0)
            self.assertEqual(len(profile["public_us"]), 128)
            self.assertEqual(source_identity(cloned), current)

    def test_deployment_tries_next_layout_after_behavior_or_latency_failure(self):
        for failure in ("behavior", "latency"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as root, ExitStack() as mocks:
                temp = Path(root)
                store = temp / "store"
                store.mkdir()
                original = temp / "original"
                original.write_bytes(b"123456")
                primary_path = temp / "primary.json"
                order = temp / "scan-order.json"
                order.write_text("[]")
                args = SimpleNamespace(
                    scan_order=order,
                    serving_head=temp / "empty-head",
                    primary=primary_path,
                    baseline=original,
                    store=store,
                    baseline_mode="leased",
                    output=temp / "decision.json",
                )
                candidates = [row("local", 6)]
                layouts = {}
                for name, blob in (("smallest", b"12"), ("second", b"123")):
                    file = temp / (name + ".bin")
                    file.write_bytes(blob)
                    layouts[name] = {"path": file}
                    candidates.append(row(name, len(blob), arena_sha256=sha256(blob).hexdigest()))
                primary_path.write_text(
                    json.dumps(
                        dict(
                            source="source",
                            selection_policy=SELECTION_POLICY,
                            baseline_layout="local",
                            baseline_arena_sha256=sha256(original.read_bytes()).hexdigest(),
                            candidates=candidates,
                            summary=dict(baseline_id="direct:local", p95_limit_us=110),
                            protocol=dict(
                                tolerance=0.1, scan_order_sha256=sha256(order.read_bytes()).hexdigest()
                            ),
                            checks=dict(by_candidate={r["id"]: [dict(passed=True)] for r in candidates}),
                        )
                    )
                )

                def profile(store, mode, *, traced=False, checks=False, compare=False):
                    is_first = store.name == "candidate-0"
                    latency = 125 if is_first and failure == "latency" else 100
                    answer = "wrong" if is_first and failure == "behavior" else "42"
                    return dict(
                        traced=traced,
                        public_p50_us=latency,
                        public_p95_us=latency,
                        cases={"pair": answer, "equality": "match"} if checks else {},
                    )

                mocks.enter_context(patch.object(benchmark, "source_identity", return_value="source"))
                mocks.enter_context(patch.object(benchmark, "fixture"))
                mocks.enter_context(patch.object(benchmark, "profile", side_effect=profile))
                mocks.enter_context(
                    patch.object(benchmark.study, "build_images", return_value=([], [], layouts))
                )
                decision = benchmark.deployment(args, temp, Mock())
                self.assertTrue(decision["eligible"])
                self.assertEqual(decision["selected_shadow"], "direct:second")
                (prior,) = decision["deployment_attempts"]
                self.assertFalse(prior["gates"]["behavior" if failure == "behavior" else "tail_latency"])
                self.assertFalse(prior["eligible"])
                self.assertEqual((temp / "selected-arena.bin").read_bytes(), b"123")
                self.assertNotIn("accounted_resident_bytes", decision["measured"]["candidate"])
