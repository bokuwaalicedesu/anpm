"""Test durable foreground handoff, recovery of an interrupted job, and callback priority."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from moc_curriculum import CurriculumTrainer
from moc_ram import RamAdmissions


EXAMPLE = {"id":"durability", "prompt":"Add a handling fee."}
ANSWER = {"answer":"USD 71", "finish_reason":"eos"}
CONTRACT = {"domain":"test", "operation":"addition"}


class CurriculumTests(unittest.TestCase):
    def test_response_available_with_slow_worker_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal, path = Path(tmp)/"curriculum", Path(tmp)/"pathways"
            store = RamAdmissions(path, sync_policy="manual")
            started, release = threading.Event(), threading.Event()
            def compile_job(example, answer, store, background_call):
                started.set()
                if not release.wait(3):
                    raise TimeoutError("worker timed out")
                store.admit(CONTRACT, ["add"], {"source":answer["answer"]})
                return {"status":"admitted","contract":CONTRACT}
            with CurriculumTrainer(journal, store, lambda _: ANSWER, compile_job) as trainer:
                receipt = trainer.teach(EXAMPLE)
                self.assertEqual(receipt["answer"], ANSWER)
                self.assertTrue(started.wait(1))
                self.assertEqual(store.records(), [])
                self.assertTrue(trainer.teach(EXAMPLE)["reused_job"])
                self.assertEqual(receipt["job_id"], trainer.activity["active_job"])
                with self.assertRaises(TimeoutError):
                    trainer.wait(receipt["job_id"], timeout=0.01)
                release.set()
                job = trainer.wait(receipt["job_id"])
                self.assertEqual(job["status"], "admitted")
            def unexpected(*args):
                raise AssertionError("Repeated model or compiler call on completed job")
            recovered = RamAdmissions(path)
            self.assertEqual(len(recovered.records()), 1)
            with CurriculumTrainer(journal, recovered, unexpected, unexpected) as trainer:
                hit = trainer.teach(EXAMPLE)
                self.assertTrue(hit["reused_job"])
                self.assertEqual(hit["answer"], ANSWER)
                self.assertEqual(trainer.wait(hit["job_id"])["attempts"], 1)

    def test_crash_restarts_from_saved_answer_without_second_teacher_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal, path = Path(tmp)/"jobs", Path(tmp)/"ram"
            crash = """
import os, sys
from moc_curriculum import CurriculumTrainer
from moc_ram import RamAdmissions
def interrupt(*args): os._exit(73)
t=CurriculumTrainer(sys.argv[1],RamAdmissions(sys.argv[2]),lambda e:{'answer':'recorded'},interrupt)
r=t.teach({'id':'crash','prompt':'Remember me'})
t.wait(r['job_id'])
"""
            child = subprocess.run([sys.executable, "-c", crash, str(journal), str(path)], timeout=5,
                                   env={**os.environ, "PYTHONPATH":str(SCRIPTS)})
            self.assertEqual(child.returncode, 73)
            with CurriculumTrainer(journal, RamAdmissions(path), lambda _: self.fail("extra teacher call"),
                                   lambda e,a,*_:{"status":"rejected","reason":a["answer"]}) as trainer:
                receipt = trainer.teach({"id":"crash","prompt":"Remember me"})
                job = trainer.wait(receipt["job_id"])
                self.assertEqual((job["attempts"], job["result"]["reason"]), (2, "recorded"))

    def test_commit_leaves_unrelated_manual_pathway_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store"
            store = RamAdmissions(path, sync_policy="manual")
            unrelated = {"domain":"other"}
            store.admit(unrelated, ["existing"], {})
            def qualify(example, answer, memory, call):
                memory.admit(CONTRACT, ["add"], {})
                return {"status": "admitted", "contract":CONTRACT}
            with CurriculumTrainer(Path(tmp)/"journal", store, lambda _:ANSWER, qualify) as t:
                self.assertEqual(t.wait(t.teach(EXAMPLE)["job_id"])["status"], "admitted")
                reopened = RamAdmissions(path)
                self.assertIsNotNone(reopened.lookup(CONTRACT))
                self.assertIsNone(reopened.lookup(unrelated))
                self.assertEqual(store.measure()["pending_records"], 1)
            store.flush()

    def test_reserved_foreground_runs_before_worker_proposal(self):
        with tempfile.TemporaryDirectory() as tmp:
            attempts = threading.Event()
            gpu_order = []
            def compile_job(example, answer, store, call):
                attempts.set()
                call(gpu_order.append, "proposal")
                return {"status":"rejected"}
            with CurriculumTrainer(Path(tmp)/"journal", RamAdmissions(Path(tmp)/"data"),
                                   lambda _:ANSWER, compile_job) as trainer:
                with trainer.foreground():
                    r = trainer.teach(EXAMPLE)
                    self.assertTrue(attempts.wait(1))
                    trainer.foreground_call(gpu_order.append, "interactive")
                    self.assertEqual(gpu_order, ["interactive"])
                job = trainer.wait(r["job_id"])
                self.assertEqual(job["background_calls"], 1)
                self.assertGreater(job["background_wait_ms"], 0)
                self.assertEqual(gpu_order, ["interactive","proposal"])

    def test_failure_is_inspectable_and_retry_uses_existing_teacher_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"ram"
            call_count = []
            def compile_job(*args):
                if not call_count:
                    call_count.append(1)
                    raise OSError("unavailable")
                return {"status":"known"}
            with CurriculumTrainer(Path(tmp)/"journal", RamAdmissions(path), lambda _:ANSWER, compile_job) as trainer:
                r = trainer.teach(EXAMPLE)
                self.assertIn("unavailable", trainer.wait(r["job_id"])["error"])
                trainer.retry(r["job_id"])
                self.assertEqual(trainer.wait(r["job_id"])["attempts"], 2)
                self.assertTrue(trainer.teach(EXAMPLE)["reused_job"])
