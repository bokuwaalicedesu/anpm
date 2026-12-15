"""Durable handoff for teacher admissions made from the interactive inference client."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import fcntl
import logging
from pathlib import Path
import threading

from moc_ram import RamAdmissions, encode, ensure_dir, fsync_dir


_executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="anpm-dendrite-learning")
_lock=threading.Lock()
_running={}
_wake=set()


def _work(path):
    from moc_curriculum import write_durable
    from moc_dendrite_training import discover
    pending=path/"dendrite-training"
    try:
        with (pending/".worker.lock").open("a") as file:
            fcntl.flock(file,fcntl.LOCK_EX)
            while True:
                ready=[marker for marker in pending.glob("*.pending")
                       if (path/(marker.stem+".apm")).is_file()]
                if not ready:
                    break
                # A private index sees the durable graph set, including changes made by other processes.
                report=discover(RamAdmissions(path))
                write_durable(pending/"latest.json",report)
                for marker in ready:
                    marker.unlink(missing_ok=True)
                fsync_dir(pending)
    except Exception:
        logging.getLogger(__name__).exception("Automatic discovery deferred; the durable teacher checkpoint can be retried")
        return False
    return True


def _drain(path):
    while True:
        with _lock:
            _wake.discard(path)
        success = _work(path)
        with _lock:
            if success and path in _wake:
                continue
            _wake.discard(path)
            _running.pop(path,None)
            return success


def resume(store):
    path=Path(store.path)
    directory=path/"dendrite-training"
    if not directory.is_dir() or not any(directory.glob("*.pending")):
        return None
    with _lock:
        _wake.add(path)
        task=_running.get(path)
        if task is None:
            task=_executor.submit(_drain,path)
            _running[path]=task
        return task


def enqueue(store,contract):
    """The caller can return the teacher's answer once the small pending marker is synced."""
    path=Path(store.path)/"dendrite-training"
    ensure_dir(path)
    marker=path/(sha256(encode(contract)).hexdigest()+".pending")
    marker.touch(exist_ok=True)
    fsync_dir(path)
    return resume(store)
