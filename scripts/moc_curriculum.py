"""Durable answer handoff and background qualification against one growing RAM store.

A receipt is durable before teach() returns. Completed attempts are the curriculum cursor.
Each job retains one immutable copy of its example and answer outside the serving store.
"""
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import re
import threading
from time import perf_counter_ns

from inkling import save_report
from moc_ram import ensure_dir, fsync_dir
from moc_ram_guard import LowMemoryError, MemoryGuard


COMPLETED = {"admitted", "known", "rejected"}
FINISHED = COMPLETED | {"failed"}
KEY = re.compile(r"[0-9a-f]{64}")


def utc():
    return datetime.now(timezone.utc).isoformat()


def ms(start):
    return (perf_counter_ns() - start) / 1e6


def fingerprint(example):
    return hashlib.sha256(json.dumps(example, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def write_durable(path, value):
    from moc_native_workers import lib as _wrk_lib, raise_workers, to_json_bytes
    rc = _wrk_lib().anpm_curriculum_write_durable(str(Path(path)).encode("utf-8"), to_json_bytes(value))
    if rc != 1:
        raise_workers(OSError)


class CurriculumTrainer:
    def __init__(self, journal_dir, store, teacher, compile_job):
        self.guard = MemoryGuard()
        self.guard.check()
        self.directory = Path(journal_dir).expanduser().resolve()
        self.store = store
        self.teacher = teacher
        self.compile_job = compile_job
        self.jobs = self.directory / "lessons"
        self.states = self.directory / "status"
        ensure_dir(self.jobs)
        ensure_dir(self.states)
        self.lock = (self.directory / ".worker.lock").open("a")
        self.changed = threading.Condition()
        self.queue = deque()
        self.submitting = set()
        self.results = {}
        self.group_depth = 0
        self.waiting_foreground = 0
        self.device_owner = None
        self.active_job = None
        self.stopping = False
        self.worker_error = None
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            scope = {"schema": "anpm.curriculum-journal.v1", "store": str(Path(store.path).resolve())}
            header = self.directory / "journal.json"
            if header.exists():
                if self._read(header) != scope:
                    raise ValueError("This journal belongs to a different ANPM checkpoint directory or format")
            else:
                write_durable(header, scope)
            self.guard.start()
            self._recover()
            self.worker = threading.Thread(target=self._run, name="anpm-acquisition", daemon=True)
            self.worker.start()
        except BaseException:
            self.guard.close()
            self.lock.close()
            raise

    @staticmethod
    def _read(path):
        return json.loads(path.read_bytes())

    def _recover(self):
        pending = []
        for path in self.jobs.glob("*.json"):
            self.guard.check()
            key = path.stem
            if not KEY.fullmatch(key):
                raise ValueError(f"Invalid curriculum job filename: {path}")
            state_path = self.states / (key + ".json")
            state = self._read(state_path) if state_path.exists() else {"status": "pending", "attempts": 0}
            if state.get("job_id", key) != key or state["status"] not in FINISHED | {"working", "pending"}:
                raise ValueError(f"Invalid curriculum state in {state_path}")
            contract = state.get("result", {}).get("contract")
            lost = state["status"] in {"admitted", "known"} and contract and self.store.lookup_execution(contract) is None
            if state["status"] in {"working", "pending"} or lost:
                state.update(status="pending")
                pending.append((path.stat().st_mtime_ns, key))
            self.results[key] = {"status":state["status"], "attempts":state["attempts"]}
        self.queue.extend(key for _, key in sorted(pending))

    def _read_job(self, key):
        job = self._read(self.jobs / (key + ".json"))
        if job.get("job_id") != key or fingerprint(job["example"]) != key:
            raise ValueError(f"Curriculum job identity mismatch: {key}")
        return job

    @property
    def activity(self):
        with self.changed:
            return {"queued": len(self.queue), "active_job": self.active_job,
                    "device_owner": self.device_owner, "waiting_foreground": self.waiting_foreground,
                    "foreground_groups": self.group_depth}

    @contextmanager
    def foreground(self):
        """Reserve consecutive foreground requests; CPU qualification may still run."""
        with self.changed:
            if self.stopping:
                raise RuntimeError("Trainer is closing")
            self.group_depth += 1
        try:
            yield self
        finally:
            with self.changed:
                self.group_depth -= 1
                self.changed.notify_all()

    @contextmanager
    def _device(self, role):
        with self.changed:
            if role == "foreground":
                self.waiting_foreground += 1
            try:
                while self.device_owner is not None or (role == "background" and
                                                        (self.group_depth or self.waiting_foreground)):
                    self.changed.wait()
                self.device_owner = role
            finally:
                if role == "foreground":
                    self.waiting_foreground -= 1
        try:
            self.guard.check()
            yield
        finally:
            with self.changed:
                self.device_owner = None
                self.changed.notify_all()

    def foreground_call(self, function, *args, **kwargs):
        """Dispatch a control/probe through the same local device arbiter."""
        with self._device("foreground"):
            return function(*args, **kwargs)

    def teach(self, example):
        """Obtain the ordinary answer, persist a handoff, enqueue it, and return without joining."""
        self.guard.check()
        start = perf_counter_ns()
        if not isinstance(example, dict) or any(not isinstance(example.get(k), str) or not example[k].strip()
                                                for k in ("id", "prompt")):
            raise ValueError("A training example needs a non-empty id and prompt")
        key = fingerprint(example)
        path = self.jobs / (key + ".json")
        with self.changed:
            while key in self.submitting:
                self.changed.wait()
            self._check_worker()
            if self.stopping:
                raise RuntimeError("Trainer is closing")
            if key in self.results:
                saved = self._read_job(key)
                return {"job_id": key, "answer": saved["answer"], "reused_job": True,
                        "teacher_wall_ms": 0.0, "foreground_wait_ms": 0.0, "enqueue_ms": 0.0,
                        "response_ready_ms": ms(start), "foreground_ms": ms(start)}
            self.submitting.add(key)
        try:
            wait_start = perf_counter_ns()
            with self._device("foreground"):
                wait_ms = ms(wait_start)
                model_start = perf_counter_ns()
                answer = self.teacher(example)
                model_ms = ms(model_start)
            ready_ms = ms(start)
            if not isinstance(answer, dict):
                raise ValueError("The teacher adapter must return a serializable result object")
            enqueue_start = perf_counter_ns()
            job = {"schema": "anpm.teacher-answer.v1", "job_id": key, "example": example, "answer": answer,
                   "teacher_wall_ms": model_ms, "foreground_wait_ms": wait_ms, "answer_at": utc()}
            write_durable(path, job)
            with self.changed:
                self.results[key] = {"status": "pending", "attempts": 0}
                self.queue.append(key)
                self.changed.notify_all()
            self.guard.check()
            return {"job_id": key, "answer": answer, "reused_job": False, "teacher_wall_ms": model_ms,
                    "foreground_wait_ms": wait_ms, "response_ready_ms": ready_ms,
                    "enqueue_ms": ms(enqueue_start), "foreground_ms": ms(start)}
        finally:
            with self.changed:
                self.submitting.remove(key)
                self.changed.notify_all()

    def _process(self, key):
        path = self.states / (key + ".json")
        state = {"job_id": key, "status": "working", "started_at": utc(),
                 "attempts": self.results[key]["attempts"] + 1}
        write_durable(path, state)
        with self.changed:
            self.results[key] = state
        device_stats = {"background_wait_ms": 0.0, "background_model_ms": 0.0, "background_calls": 0}
        def background_call(function, *args, **kwargs):
            wait_start = perf_counter_ns()
            with self._device("background"):
                device_stats["background_wait_ms"] += ms(wait_start)
                device_stats["background_calls"] += 1
                begin = perf_counter_ns()
                try:
                    return function(*args, **kwargs)
                finally:
                    device_stats["background_model_ms"] += ms(begin)

        begin = perf_counter_ns()
        try:
            job = self._read_job(key)
            result = self.compile_job(job["example"], job["answer"], self.store, background_call)
            status = result["status"]
            if status not in COMPLETED:
                raise ValueError(f"Invalid qualification outcome: {status}")
            if status in {"admitted", "known"}:
                # Commit before advancing the durable lesson cursor, including under batch/manual policy.
                if result.get("contract") is None:
                    self.store.flush()
                else:
                    self.store.flush(context=result["contract"])
                # Journal the optional shared ports only after the teacher graph itself is durable.
                # A stopped worker retries from this lesson's saved teacher observation.
                from moc_ram import RamAdmissions
                if isinstance(self.store, RamAdmissions):
                    from moc_dendrite_training import discover
                    result["dendrite_discovery"] = discover(self.store, job, result.get("contract"), self.guard.check)
            completed = dict(state, result=result, status=status)
        except LowMemoryError:
            # An interrupted working record is eligible for recovery from its durable teacher answer.
            raise
        except Exception as exc:
            completed = dict(state, status="failed", error=f"{type(exc).__name__}: {exc}")
        completed.update(training_ms=ms(begin), finished_at=utc(), **device_stats)
        write_durable(path, completed)
        with self.changed:
            self.results[key] = {"status":completed["status"], "attempts": completed["attempts"]}
            self.active_job = None
            self.changed.notify_all()

    def _run(self):
        try:
            while True:
                with self.changed:
                    self.changed.wait_for(lambda: self.queue or (self.stopping and not self.submitting))
                    if not self.queue:
                        return
                    self.active_job = self.queue.popleft()
                self.guard.check()
                self._process(self.active_job)
        except Exception as exc:
            with self.changed:
                self.worker_error = exc
                self.active_job = None
                self.changed.notify_all()

    def _check_worker(self):
        if isinstance(self.worker_error, LowMemoryError):
            raise self.worker_error
        if self.worker_error is not None:
            raise RuntimeError(f"Training journal worker stopped: {self.worker_error}") from self.worker_error

    def retry(self, key):
        """Retry a failed attempt using its already-durable answer."""
        with self.changed:
            self._check_worker()
            if self.stopping or self.results[key]["status"] != "failed":
                raise ValueError("Only a failed job in an open journal can be retried")
            state = dict(self.results[key], status="pending")
            write_durable(self.states / (key + ".json"), state)
            self.results[key] = state
            self.queue.append(key)
            self.changed.notify_all()

    def wait(self, key, timeout=None):
        with self.changed:
            if key not in self.results:
                raise KeyError(key)
            if not self.changed.wait_for(lambda: self.worker_error is not None or self.results[key]["status"] in FINISHED,
                                         timeout=timeout):
                raise TimeoutError(f"Training job {key} is still in progress")
            self._check_worker()
            return self._read(self.states / (key + ".json"))

    def close(self):
        with self.changed:
            self.stopping = True
            self.changed.notify_all()
        self.worker.join()
        self.guard.close()
        self.lock.close()
        self._check_worker()

    def __enter__(self):
        return self

    def __exit__(self, *ignored):
        self.close()
