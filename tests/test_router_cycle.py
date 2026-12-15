from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_router_cycle as cycle
from moc_ram_guard import LowMemoryError


def native(key="ordinary", answer="fixture answer"):
    return dict(
        id=key,
        answer=answer,
        finish_reason="eos",
        route="inkling",
        prompt_rows=5,
        decode_rows=2,
        elapsed_ms=1.4,
    )


def proposal(item, nominate):
    label = nominate("Classify this fixture.", ["LEFT", "RIGHT"])
    return dict(
        decision="verified",
        proposed_domain="fixture",
        reason="fixture check passed",
        rules=[dict(key="fixture-key", label=label, proof=dict(cold_only="evidence"))],
    )


class RouterCycleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.root = self.path / cycle.FOLDER
        env = patch.dict(os.environ, ANPM_ROUTER_TEACHING="manual", ANPM_ROUTER_RETRY_S="1")
        env.start()
        self.addCleanup(env.stop)
        self.teacher = Mock(return_value=native("nomination", "LEFT"))

    def submit(self, key="ordinary", prompt="First request", **kwargs):
        run = dict(
            id="request-" + key,
            route="inkling",
            instant="2026-12-12T12:00:00Z",
            variant="text",
            admission={"decision": "unrecognized"},
            native=native(key),
        )
        run.update(kwargs)
        return cycle.enqueue_text(self.path, prompt=prompt, run=run)

    def drain(self, verifier=proposal, check=lambda: None):
        return cycle.drain(self.path, teacher=self.teacher, verifier=verifier, check=check)

    def test_readonly_dedup_and_binary_verified_release(self):
        self.assertIsNone(cycle.status(self.path, "invalid"))
        self.assertFalse(cycle.resume(self.path))
        self.assertEqual(cycle.status(self.path)["finished"], 0)
        self.assertFalse(self.root.exists())
        receipt = self.submit()
        self.assertEqual(self.submit()["decision"], "duplicate")
        self.assertEqual(cycle.status(self.path, receipt["id"])["state"], "pending")
        with self.assertRaisesRegex(ValueError, "Conflicting fallback"):
            self.submit(prompt="Different prompt, same receipt")
        self.teacher.assert_not_called()
        self.assertEqual(self.drain()["completed"], 1)
        bank = (self.root / "model.bin").read_bytes()
        self.assertTrue(bank.startswith(cycle.BANK_MAGIC))
        self.assertNotIn(b"cold_only", bank)
        self.assertEqual(
            cycle.active_model(self.path)["rules"],
            [dict(key="fixture-key", label="LEFT", kind="request", family="request")],
        )
        detail = cycle.status(self.path, receipt["id"])
        self.assertEqual(
            (detail["decision"], detail["teacher_positions"], detail["state"]), ("verified", 7, "done")
        )
        self.assertEqual(cycle.status(self.path)["last_cycle"]["items"][0]["proposed_domain"], "fixture")
        self.assertIn("cold_only", (self.root / "done" / (receipt["id"] + ".json")).read_text())
        self.assertEqual(self.submit()["decision"], "duplicate")
        self.assertEqual(self.drain()["decision"], "idle")
        self.teacher.assert_called_once()

    def test_capture_limits_explicit_modes_and_gate_failures(self):
        for mode in ["inkling-only", "control", "bypass", "anpm-only"]:
            self.assertEqual(self.submit(mode=mode)["decision"], "skipped")
        for route in ["moc", "anpm"]:
            self.assertEqual(self.submit(route=route)["decision"], "skipped")
        self.assertEqual(self.submit(native={})["decision"], "skipped")
        with patch.dict(os.environ, ANPM_ROUTER_TEACHING="off"):
            self.assertFalse(cycle.enabled(self.path))
            self.assertEqual(self.submit()["decision"], "disabled")
            self.assertEqual(cycle.active_model(self.path)["generation"], 0)
        self.assertFalse(self.root.exists())
        rec = cycle.enqueue_scene(
            self.path,
            prompt="unknown visual request",
            inference=dict(
                mode="anpm-enabled",
                engine_route="inkling",
                teacher_request_id="real-shape",
                prompt_positions=2,
                decode_positions=4,
                finish_reason="eos",
            ),
            kick=False,
        )
        self.assertEqual(rec["decision"], "queued")
        self.teacher.return_value = native("classify", "UNKNOWN")
        self.assertEqual(self.drain(cycle._teach)["completed"], 1)
        detail = cycle.status(self.path, rec["id"])
        self.assertEqual((detail["decision"], detail["classification"]), ("withheld", "UNKNOWN"))
        self.assertEqual(cycle.active_model(self.path)["rules"], [])

    def test_interrupted_foreground_never_creates_qualification_requests(self):
        for number, teacher in enumerate(
            [native("empty", ""), dict(native("partial"), finish_reason="limit")]
        ):
            row = self.submit(prompt=f"fixture {number}", native=teacher)
            self.drain(cycle._teach)
            detail = cycle.status(self.path, row["id"])
            self.assertEqual((detail["decision"], detail["teacher_positions"]), ("withheld", 0))
        self.teacher.assert_not_called()

    def test_concurrent_capture_and_workers_share_one_receipt_and_one_qualification(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            submissions = list(pool.map(lambda _: self.submit(), range(16)))
        self.assertEqual(len({r["id"] for r in submissions}), 1)
        self.assertEqual(sum(r["decision"] == "queued" for r in submissions), 1)
        with ThreadPoolExecutor(max_workers=6) as pool:
            batches = list(pool.map(lambda _: self.drain(), range(12)))
        self.assertEqual(sum(r["completed"] for r in batches), 1)
        self.teacher.assert_called_once()
        self.assertEqual(cycle.status(self.path)["pending"], 0)

    def test_retry_after_probe_uses_durable_observation(self):
        receipt = self.submit()

        def fail_once(item, nominate):
            proposal(item, nominate)
            raise RuntimeError("simulated interruption before validation")

        self.assertEqual(self.drain(fail_once)["decision"], "retry")
        self.assertEqual(cycle.status(self.path, receipt["id"])["attempts"], 1)
        self.assertEqual(cycle.active_model(self.path)["generation"], 0)
        self.teacher.side_effect = AssertionError("old probe counted twice")
        self.assertTrue(self.drain()["published"])
        self.assertEqual(cycle.active_model(self.path)["generation"], 1)
        self.teacher.assert_called_once()

    def test_conflict_quarantine_and_corrupt_successor_defers(self):
        self.submit()
        self.drain()
        self.teacher.return_value = native("contradictory", "RIGHT")
        self.submit("later")
        self.drain()
        model = cycle.active_model(self.path)
        self.assertEqual((model["rules"], model["conflicts"]), ([], [["request", "fixture-key"]]))
        self.submit("again")
        self.assertFalse(self.drain()["published"])
        self.assertEqual(cycle.active_model(self.path)["generation"], 2)
        path = self.root / "model.bin"
        broken = bytearray(path.read_bytes())
        broken[-1] ^= 15
        path.write_bytes(broken)
        rejected = cycle.active_model(self.path)
        self.assertEqual(rejected["rules"], [])
        self.assertIn("checksum", rejected["error"])
        self.submit("further")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.drain()
        self.assertEqual(path.read_bytes(), bytes(broken))

    def test_reserve_blocks_before_asking_or_publication_and_rejoins(self):
        observation = self.submit()

        def stop():
            raise LowMemoryError("reserve")

        self.assertEqual(self.drain(check=stop)["decision"], "retry")
        self.teacher.assert_not_called()
        self.assertEqual(cycle.active_model(self.path)["generation"], 0)
        trips = 0

        def stop_at_publication():
            nonlocal trips
            trips += 1
            if trips == 4:
                stop()

        self.assertEqual(self.drain(check=stop_at_publication)["decision"], "paused")
        self.teacher.assert_called_once()
        self.assertTrue((self.root / "prepared" / (observation["id"] + ".json")).exists())
        self.assertEqual(cycle.active_model(self.path)["generation"], 0)
        self.teacher.side_effect = AssertionError("repeat teacher after durable evidence")
        self.assertEqual(self.drain()["decision"], "finished")
        self.assertEqual(cycle.active_model(self.path)["generation"], 1)
        with patch.dict(os.environ, ANPM_ROUTER_RESERVE_PERCENT="5"):
            self.assertEqual(cycle.status(self.path)["policy"]["reserve"], 10)
        with patch.dict(os.environ, ANPM_ROUTER_TEACHING="off"):
            self.assertEqual(cycle.active_model(self.path)["generation"], 0)

    def test_single_deferred_item_survives_process_exit_and_is_finished_without_a_service_call(self):
        # A crash can occur after validation, just before publication. No live model is needed here.
        receipt = self.submit()
        count = 0

        def stop():
            nonlocal count
            count += 1
            if count == 4:
                raise LowMemoryError("restart")

        self.assertEqual(self.drain(check=stop)["decision"], "paused")
        with patch.dict(
            os.environ, ANPM_ROUTER_TEACHING="on", ANPM_ROUTER_MAX_WAIT_S="0", ANPM_ROUTER_RETRY_S="1"
        ):
            self.assertTrue(cycle.resume(self.path))
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and cycle.status(self.path, receipt["id"])["state"] != "done":
                time.sleep(0.1)
            self.assertEqual(cycle.status(self.path, receipt["id"])["state"], "done")
            self.assertFalse(cycle.resume(self.path))
        self.teacher.assert_called_once()
