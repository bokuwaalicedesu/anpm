"""Linux/WSL durable sleep scheduling, ownership, restart and foreground priority."""
from contextlib import nullcontext
from datetime import datetime
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import moc_auto_sleep as sleep
from moc_ram_guard import LowMemoryError


class SleepScheduler(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Path(self.tmp.name) / "pathways"
        self.folder = self.store / sleep.DIRECTORY
        env = patch.dict(os.environ, ANPM_AUTO_SLEEP="on")
        env.start()
        self.addCleanup(env.stop)
        self.workers = []

    def owner(self):
        fd = os.open(self.folder / "worker.lock", os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd

    def join_worker(self):
        for thread in self.workers:
            thread.join(10)
            self.assertFalse(thread.is_alive())

    def test_disabled_store_has_no_side_effects(self):
        with patch.dict(os.environ, ANPM_AUTO_SLEEP="off"):
            sleep.resume(self.store)
            sleep.notify(self.store, "admission", "record")
            with sleep.activity(self.store):
                self.assertEqual(sleep.status(self.store)["phase"], "disabled")
            self.assertFalse(self.store.exists())

    def test_reconciles_durable_records_and_deduplicates(self):
        sleep.configure(self.store, mode="manual")
        path = self.store / "new.apm"
        path.write_bytes(b"fixture")
        sleep.resume(self.store)  # Startup between the source commit and its notification.
        sleep.notify(self.store, "admission", path)
        sleep.resume(self.store)
        self.assertEqual(sleep.status(self.store)["pending"], 1)
        path.write_bytes(b"replacement")
        sleep.notify(self.store, "admission", path)
        sleep.resume(self.store)
        self.assertEqual(sleep.status(self.store)["pending"], 2)
        self.assertEqual(sleep.status(self.store)["phase"], "manual")

    def test_abrupt_exit_after_first_checkpoint_before_notification(self):
        code = """import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import moc_auto_sleep as sleep
path = Path(sys.argv[2])
sleep.prepare(path)
with (path / 'lesson.apm').open('wb') as out:
    out.write(b'durable checkpoint fixture')
    out.flush()
    os.fsync(out.fileno())
os._exit(17)
"""
        done = subprocess.run([sys.executable, "-c", code, str(SCRIPTS), str(self.store)])
        self.assertEqual(done.returncode, 17)
        sleep.resume(self.store)
        self.assertEqual(sleep.status(self.store)["pending"], 1)
        sleep.resume(self.store)
        self.assertEqual(sleep.status(self.store)["pending"], 1)

    def test_real_checkpoint_notice_does_not_wait_for_queue_fsync(self):
        sleep.prepare(self.store)
        event = self.store / "test.apm"
        event.write_bytes(b"lesson")
        started, release = threading.Event(), threading.Event()
        commit = sleep._commit_events
        def blocked(*args):
            started.set()
            if not release.wait(4):
                raise RuntimeError("synchronous notification blocked learning")
            return commit(*args)
        with patch.object(sleep, "_commit_events", blocked):
            try:
                sleep.notify(self.store, "test", event)
                self.assertTrue(started.wait(3))
            finally:
                release.set()
            sleep.settle_notifications(self.store)
        self.assertEqual(sleep.status(self.store)["pending"], 1)

    def test_foreground_marker_failure_inhibits_sleep_but_yields_request(self):
        with patch.object(sleep, "_Marker", side_effect=OSError("tmpfs unavailable")), self.assertLogs(level="ERROR"):
            with sleep.activity(self.store):
                with patch.object(sleep, "_kick"):
                    self.assertEqual(sleep.request(self.store)["phase"], "foreground monitor unavailable")
            self.assertEqual(sleep.status(self.store)["phase"], "foreground monitor unavailable")
        # The process can keep serving. Shutdown clears its own inhibition.
        marker = sleep.MARKERS.pop((self.store, os.getpid()))
        marker.close()
        self.assertEqual(sleep.status(self.store)["phase"], "ready")

    def test_automatic_runs_once_after_two_real_admissions(self):
        from moc_ram import RamAdmissions
        sleep.configure(self.store, min_changes=2, idle_seconds=0)
        store = RamAdmissions(self.store)
        with sleep.activity(self.store):
            store.admit({"operation": "fixture-one"}, ["one"], {"source": "test"})
            self.assertEqual(sleep.status(self.store)["pending"], 1)
            store.admit({"operation": "fixture-two"}, ["two"], {"source": "test"})
            self.assertEqual(sleep.status(self.store)["phase"], "foreground active")
        self.assertTrue(sleep.wait(self.store, 15), sleep.status(self.store))
        r = sleep.status(self.store)
        self.assertEqual(r["completed_cycles"], 1)
        self.assertEqual(r["last_result"]["trigger"], "automatic")
        self.assertEqual(r["last_result"]["pathways"], 2)
        self.assertEqual(r["last_result"]["changes"], 2)

    def test_time_window_midnight_and_validation(self):
        cfg = sleep.configure(self.store, window_start="22:00", window_end="06:00")
        zone = ZoneInfo(cfg["timezone"])
        for hour in (0, 5, 6, 12, 21, 22, 23):
            at = datetime(2026, 12, 1, hour, tzinfo=zone).timestamp()
            self.assertEqual(sleep._in_window(cfg, at), hour < 6 or hour >= 22)
        for change in (dict(min_changes=0), dict(idle_seconds=-1), dict(timezone="invalid"),
                       dict(window_start=""), dict(mode="event"), dict(min_changes=True)):
            with self.assertRaises(ValueError):
                sleep.configure(self.store, **change)
        self.assertEqual(sleep.policy(self.store), cfg)

    def test_threshold_and_idle_are_both_required(self):
        with patch.object(sleep, "_kick"):
            sleep.configure(self.store, idle_seconds=2, min_changes=2)
            sleep.notify(self.store, "test", "a")
            self.assertEqual(sleep.status(self.store)["phase"], "waiting for changes")
            sleep.notify(self.store, "test", "a")
            sleep.notify(self.store, "test", "b")
            self.assertEqual(sleep.status(self.store)["phase"], "waiting for idle")
            state = sleep._read(self.folder)
            self.assertEqual(sleep._phase(self.store, state, now=time.time()+3), "ready")

    def test_manual_coalesces_across_processes_and_waits_for_foreground(self):
        sleep.configure(self.store, mode="manual", idle_seconds=600,
                        window_start="23:58", window_end="23:59")
        # A separate live serving process remains active across both manual requests.
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0,sys.argv[1]); import moc_auto_sleep as s\n"
             "with s.activity(sys.argv[2]):\n print('busy',flush=True); input()",
             str(SCRIPTS), str(self.store)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "busy")
            sleep.request(self.store)
            second = sleep.request(self.store)
            self.assertEqual(second["phase"], "foreground active")
            self.assertTrue(second["manual_pending"])
        finally:
            child.communicate("\n", timeout=5)
        self.assertTrue(sleep.wait(self.store, 15), sleep.status(self.store))
        result = sleep.status(self.store)
        self.assertEqual(result["completed_cycles"], 1)
        self.assertEqual(result["last_result"]["trigger"], "manual")
        self.assertEqual(result["last_result"]["changes"], 0)
        self.assertEqual(result["last_result"]["teacher_positions"], 0)
        self.assertTrue(Path(result["last_result"]["receipt"]).is_file())

    def test_admission_during_sleep_remains_pending(self):
        sleep.configure(self.store, mode="manual")
        started, release = threading.Event(), threading.Event()
        def execute(path, stamp):
            started.set()
            if not release.wait(5):
                raise RuntimeError("timed out")
            return dict(status="retained", reason="test pass")
        with patch.object(sleep, "_kick"), patch.object(sleep, "_execute", execute), patch("os.nice"):
            sleep.notify(self.store, "test", "one")
            sleep.request(self.store)
            thread = threading.Thread(target=sleep._worker, args=(self.store, self.owner()))
            self.workers.append(thread)
            thread.start()
            try:
                self.assertTrue(started.wait(5))
                sleep.notify(self.store, "test", "two")
                sleep.request(self.store)  # Already in flight.
            finally:
                release.set()
            self.join_worker()
        result = sleep.status(self.store)
        self.assertEqual(result["pending"], 1)
        self.assertEqual(result["completed_cycles"], 1)
        self.assertEqual(result["last_result"]["changes"], 1)

    def test_recover_finished_receipt_after_process_death(self):
        with patch.object(sleep, "_kick"):
            sleep.configure(self.store, mode="manual")
            sleep.request(self.store)
            with sleep._transaction(self.folder) as s:
                s.update(running=dict(id="before-crash", events={}, manual=True, executing=True),
                         manual=False)
                sleep._write(self.folder / "state.json", s)
                sleep._write(self.folder / "runs/before-crash.json", dict(status="retained"))
        with patch.object(sleep, "_execute", side_effect=AssertionError("repeat")), patch("os.nice"):
            sleep._worker(self.store, self.owner())
        result = sleep.status(self.store)
        self.assertEqual(result["completed_cycles"], 1)
        self.assertFalse(result["manual_pending"])

    def test_operational_failure_is_retained_and_retried(self):
        class StopAfterFailure(Exception):
            pass
        sleep.configure(self.store, mode="manual")
        with patch.object(sleep, "_kick"), patch("os.nice"):
            sleep.request(self.store)
            with patch.object(sleep, "_execute", side_effect=LowMemoryError("10% reserve")), \
                 patch.object(sleep, "_wait_for_wake", side_effect=StopAfterFailure):
                with self.assertRaises(StopAfterFailure):
                    sleep._worker(self.store, self.owner())
            result = sleep.status(self.store)
            self.assertEqual(result["phase"], "retry scheduled")
            self.assertTrue(result["manual_pending"])
            self.assertIn("10% reserve", result["last_error"])
            failed_id = sleep._read(self.folder)["running"]["id"]
            sleep.notify(self.store, "Later change", "later-checkpoint")
            retry = sleep.request(self.store)
            self.assertEqual(retry["phase"], "ready")
            self.assertEqual(sleep._read(self.folder)["running"]["id"], failed_id)
            with patch.object(sleep, "_execute", return_value=dict(status="retained")):
                sleep._worker(self.store, self.owner())
        final = sleep.status(self.store)
        self.assertEqual(final["completed_cycles"], 2)
        self.assertEqual(final["pending"], 0)
        self.assertEqual(final["last_result"]["changes"], 1)

    def test_new_foreground_interrupts_an_active_cycle(self):
        sleep.configure(self.store, mode="manual")
        def run(path, *, check):
            check()
            with sleep.activity(path):
                pass
            check()
        with patch("moc_sleep_cycle.run_cycle", run), \
             patch("moc_ram_guard.guarded_training", return_value=nullcontext(type("G", (), {"check":lambda self: None})())):
            with self.assertRaises(sleep.ForegroundPriority):
                sleep._execute(self.store, 0)


if __name__ == "__main__":
    unittest.main()
