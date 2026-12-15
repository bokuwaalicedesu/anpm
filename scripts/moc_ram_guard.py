"""Thin Python FFI bridge to C++20 libanpm_store.so physical-memory reserve guard."""
from contextlib import contextmanager
import ctypes as C
import os
from pathlib import Path
import platform
import threading

from moc_native_store import lib, raise_native, take_json

FLOOR_PERCENT = 10
_WSL = "microsoft" in platform.release().lower()


class LowMemoryError(RuntimeError):
    def __init__(self, message, snapshot=None):
        super().__init__(message)
        self.snapshot = snapshot or {}


def host_memory():
    avail, total = C.c_uint64(), C.c_uint64()
    if lib().anpm_ram_host_memory(C.byref(avail), C.byref(total)) < 0:
        raise_native(OSError)
    return avail.value, total.value


def cgroup_limits(proc=Path("/proc"), mount=Path("/sys/fs/cgroup")):
    out = C.c_void_p()
    if lib().anpm_ram_cgroup_limits(os.fsencode(proc), os.fsencode(mount), C.byref(out)) < 0:
        raise_native(OSError)
    return {k: (v[0], v[1]) for k, v in take_json(out).items()}


def memory_snapshot():
    try:
        if host_memory is _ORIG_HOST_MEMORY:
            out = C.c_void_p()
            if lib().anpm_ram_snapshot(1 if _WSL else 0, C.byref(out)) < 0:
                raise_native(OSError)
            return take_json(out)
        # Support unit tests monkey-patching host_memory()
        out = C.c_void_p()
        if lib().anpm_ram_snapshot(0, C.byref(out)) < 0:
            raise_native(OSError)
        snap = take_json(out)
        if _WSL:
            avail, total = host_memory()
            if not 0 <= avail <= total or total == 0:
                raise ValueError("Invalid capacity for windows_host")
            snap["windows_host"] = {
                "available_bytes": avail,
                "total_bytes": total,
                "available_percent": round(100 * avail / total, 3),
            }
        return snap
    except (OSError, KeyError, ValueError) as exc:
        raise LowMemoryError(f"Training stopped because RAM headroom could not be measured: {exc}") from exc


def require_headroom():
    if memory_snapshot is _ORIG_MEMORY_SNAPSHOT and host_memory is _ORIG_HOST_MEMORY:
        out = C.c_void_p()
        rc = lib().anpm_ram_require_headroom(FLOOR_PERCENT, 1 if _WSL else 0, C.byref(out))
        if rc == 1:
            return take_json(out)
        if rc == 0:
            err = take_json(out)
            raise LowMemoryError(err["message"], err["snapshot"])
        msg = lib().anpm_store_last_error().decode("utf-8", errors="replace")
        raise LowMemoryError(msg)
    snapshot = memory_snapshot()
    for scope, row in snapshot.items():
        if row["available_bytes"] * 100 <= FLOOR_PERCENT * row["total_bytes"]:
            raise LowMemoryError(
                f"Training stopped at {row['available_percent']:.3f}% available RAM in {scope} "
                f"(reserve {FLOOR_PERCENT}%).",
                snapshot,
            )
    return snapshot


_ORIG_HOST_MEMORY = host_memory
_ORIG_MEMORY_SNAPSHOT = memory_snapshot


class MemoryGuard:
    """Latch an observed threshold crossing, including while a teacher request is active."""
    def __init__(self, interval=0.5):
        self.interval = interval
        self.error = None
        self.closed = threading.Event()
        self.thread = None

    def check(self):
        if self.error:
            raise self.error
        try:
            snapshot = require_headroom()
        except LowMemoryError as exc:
            self.error = exc
            raise
        if self.error:
            raise self.error
        return snapshot

    def _watch(self):
        while not self.closed.wait(self.interval):
            try:
                self.check()
            except LowMemoryError:
                return

    def start(self):
        self.check()
        self.thread = threading.Thread(name="anpm-ram-watch", target=self._watch, daemon=True)
        self.thread.start()
        return self

    def close(self):
        self.closed.set()
        if self.thread is not None:
            self.thread.join()


@contextmanager
def guarded_training():
    guard = MemoryGuard().start()
    try:
        yield guard
        guard.check()
    finally:
        guard.close()


if __name__ == "__main__":
    import json
    print(json.dumps(require_headroom(), indent=2))
