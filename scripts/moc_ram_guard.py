"""WSL/host physical-memory reserve for ANPM training. Swap is never counted."""
import atexit
from contextlib import contextmanager
from pathlib import Path
import platform
import select
import shutil
import subprocess
import threading

FLOOR_PERCENT = 10
_WSL = "microsoft" in platform.release().lower()
_HOST_LOCK = threading.Lock()
_HOST_PROBE = None
_HOST_COMMAND = (
    "Add-Type -AssemblyName Microsoft.VisualBasic; "
    "$m=New-Object Microsoft.VisualBasic.Devices.ComputerInfo; "
    'while ($null -ne [Console]::ReadLine()) { '
    '[Console]::WriteLine("$($m.AvailablePhysicalMemory) $($m.TotalPhysicalMemory)"); [Console]::Out.Flush() }'
)


@atexit.register
def _close_probe():
    global _HOST_PROBE
    if _HOST_PROBE is not None:
        _HOST_PROBE.stdin.close()
        try:
            _HOST_PROBE.wait(timeout=1)
        except subprocess.TimeoutExpired:
            _HOST_PROBE.kill()
            _HOST_PROBE.wait()
        _HOST_PROBE.stdout.close()
        _HOST_PROBE = None


class LowMemoryError(RuntimeError):
    def __init__(self, message, snapshot=None):
        super().__init__(message)
        self.snapshot = snapshot or {}


def host_memory():
    """Use WSL interop for the physical PC counter, including from a WSLg systemd unit."""
    global _HOST_PROBE
    with _HOST_LOCK:
        if _HOST_PROBE is None:
            binary = shutil.which("powershell.exe") or "/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe"
            _HOST_PROBE = subprocess.Popen(
                ["/init", binary, "-NoProfile", "-NonInteractive", "-NoLogo", "-Command", _HOST_COMMAND],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            )
        try:
            _HOST_PROBE.stdin.write(b"?\n")
            if not select.select([_HOST_PROBE.stdout], [], [], 5)[0]:
                raise OSError("Windows physical memory counter timed out")
            available, total = map(int, _HOST_PROBE.stdout.readline().split())
        except (OSError, ValueError):
            _close_probe()
            raise
        return available, total


def cgroup_limits(proc=Path("/proc"), mount=Path("/sys/fs/cgroup")):
    """Report each finite cgroup-v2 ancestor cap, or the v1 memory hierarchy."""
    lines = (proc/"self/cgroup").read_text().splitlines()
    v1 = next((s.split(":",2)[2] for s in lines if "memory" in s.split(":",2)[1].split(",")), None)
    unified = next((s[3:] for s in lines if s.startswith("0::")), None)
    if v1 is not None:
        root, subgroup, limit_file, current_file = mount/"memory", v1, "memory.limit_in_bytes", "memory.usage_in_bytes"
    elif unified is not None:
        root, subgroup, limit_file, current_file = mount, unified, "memory.max", "memory.current"
    else:
        return {}
    if not root.is_dir():
        raise OSError("Memory cgroup mount unavailable")
    rel = Path(subgroup.lstrip("/"))
    if ".." in rel.parts:
        raise ValueError("Unresolvable memory cgroup")
    current = root / rel
    result = {}
    while True:
        if not current.is_dir():
            raise OSError(f"Unavailable memory cgroup {current}")
        cap = current / limit_file
        if cap.exists():
            raw = cap.read_text().strip()
            # The v1 kernel uses a page-rounded LONG_MAX for an unlimited cgroup.
            if raw != "max" and int(raw) < 2**60:
                limit = int(raw)
                used = int((current/current_file).read_text())
                if used < 0:
                    raise ValueError("Invalid cgroup usage")
                result["cgroup:" + str(current.relative_to(root))] = (max(0,limit-used),limit)
        if current == root:
            break
        current = current.parent
    return result


def memory_snapshot():
    try:
        mem = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            if key in ("MemTotal","MemAvailable"):
                n, unit = value.split()
                if unit != "kB":
                    raise ValueError(f"Unexpected unit for {key}")
                mem[key] = int(n) * 1024
        counters = {"linux":(mem["MemAvailable"], mem["MemTotal"]), **cgroup_limits()}
        if _WSL:
            counters["windows_host"] = host_memory()
        snapshot = {}
        for scope, (available,total) in counters.items():
            if not 0 <= available <= total or total == 0:
                raise ValueError(f"Invalid capacity for {scope}")
            snapshot[scope] = {"available_bytes":available,"total_bytes":total,
                               "available_percent":round(100*available/total,3)}
        return snapshot
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        raise LowMemoryError(f"Training stopped because RAM headroom could not be measured: {exc}") from exc


def require_headroom():
    snapshot = memory_snapshot()
    for scope, row in snapshot.items():
        if row["available_bytes"] * 100 <= FLOOR_PERCENT * row["total_bytes"]:
            raise LowMemoryError(f"Training stopped at {row['available_percent']:.3f}% available RAM in {scope} "
                                 f"(reserve {FLOOR_PERCENT}%).", snapshot)
    return snapshot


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
        self.thread = threading.Thread(name="anpm-ram-watch",target=self._watch,daemon=True)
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
