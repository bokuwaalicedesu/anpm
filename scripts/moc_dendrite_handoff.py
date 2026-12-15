"""Durable handoff for teacher admissions (backed by C++20 libanpm_sleep.so)."""
from concurrent.futures import Future, ThreadPoolExecutor
import ctypes as C
import fcntl
from hashlib import sha256
import logging
import os
from pathlib import Path
import threading

import moc_dendrite_training
from moc_native_sleep import lib as _sleep_lib, raise_sleep, to_json_bytes
from moc_ram import RamAdmissions, encode, ensure_dir, fsync_dir

_ORIG_DISCOVER = moc_dendrite_training.discover
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="anpm-dendrite-learning")
_lock = threading.Lock()
_running = {}
_wake = set()


class _NativeTask:
    def __init__(self, path):
        self._path = path

    def result(self, timeout=30.0):
        rc = _sleep_lib().anpm_dendrite_handoff_wait(os.fsencode(self._path), float(timeout))
        if rc < 0:
            raise_sleep(rc, OSError)
        return rc == 1


def _work_py(path):
    from moc_curriculum import write_durable

    pending = path / "dendrite-training"
    try:
        with (pending / ".worker.lock").open("a") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            while True:
                ready = [marker for marker in pending.glob("*.pending") if (path / (marker.stem + ".apm")).is_file()]
                if not ready:
                    break
                report = moc_dendrite_training.discover(RamAdmissions(path))
                write_durable(pending / "latest.json", report)
                for marker in ready:
                    marker.unlink(missing_ok=True)
                fsync_dir(pending)
    except Exception:
        logging.getLogger(__name__).exception(
            "Automatic discovery deferred; the durable teacher checkpoint can be retried"
        )
        return False
    return True


def _drain_py(path):
    while True:
        with _lock:
            _wake.discard(path)
        success = _work_py(path)
        with _lock:
            if success and path in _wake:
                continue
            _wake.discard(path)
            _running.pop(path, None)
            return success


def resume(store):
    path = Path(getattr(store, "path", store)).expanduser().resolve()
    directory = path / "dendrite-training"
    if not directory.is_dir() or not any(directory.glob("*.pending")):
        return None
    if moc_dendrite_training.discover is _ORIG_DISCOVER:
        rc = _sleep_lib().anpm_dendrite_handoff_resume(os.fsencode(path))
        if rc < 0:
            raise_sleep(rc, OSError)
        return _NativeTask(path) if rc == 1 else None
    with _lock:
        _wake.add(path)
        task = _running.get(path)
        if task is None:
            task = _executor.submit(_drain_py, path)
            _running[path] = task
        return task


def enqueue(store, contract):
    """Persist pending marker and launch C++20 background dendrite discovery."""
    path = Path(getattr(store, "path", store)).expanduser().resolve()
    if moc_dendrite_training.discover is _ORIG_DISCOVER:
        rc = _sleep_lib().anpm_dendrite_handoff_enqueue(os.fsencode(path), to_json_bytes(contract))
        if rc < 0:
            raise_sleep(rc, OSError)
        return _NativeTask(path) if rc == 1 else None
    folder = path / "dendrite-training"
    ensure_dir(folder)
    marker = folder / (sha256(encode(contract)).hexdigest() + ".pending")
    marker.touch(exist_ok=True)
    fsync_dir(folder)
    return resume(store)
