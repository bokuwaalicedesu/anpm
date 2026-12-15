"""Durable, per-store scheduling for ANPM's offline consolidation worker (Linux/WSL)."""
from contextlib import contextmanager
from datetime import datetime
import atexit
import fcntl
from functools import lru_cache
from hashlib import sha256
from itertools import chain
import json
import logging
import math
import mmap
import os
from pathlib import Path
import re
import select
import struct
import subprocess
import sys
import threading
import time
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT = dict(mode="automatic", min_changes=8, idle_seconds=60, window_start="",
               window_end="", timezone="Asia/Tokyo")
DIRECTORY = "sleep-v1"
BUSY = 1 << 63
MARK = struct.Struct("=Q")
LOCK = threading.RLock()
MARKERS = {}
POLL = 0.5
BATCH_DELAY = 0.08
LOCAL = threading.Condition()
QUEUES = {}


@lru_cache(maxsize=64)
def _absolute(s):
    return Path(s).expanduser().resolve()


def _store(path):
    return _absolute(os.fspath(getattr(path, "path", path)))


def enabled(path):
    """Only the configured growing store participates unless explicitly overridden."""
    override = os.environ.get("ANPM_AUTO_SLEEP", "").lower()
    if override:
        return override in ("1", "yes", "true", "on")
    home = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    default = os.environ.get("ANPM_CHECKPOINT_DIR") or os.path.join(home, "anpm", "pathways")
    return _store(path) == _absolute(default)


def _validate(values):
    if set(values) != set(DEFAULT):
        raise ValueError("Unknown sleep policy field")
    if values["mode"] not in ("automatic", "manual"):
        raise ValueError("Choose automatic or manual sleep")
    if type(values["min_changes"]) is not int or values["min_changes"] < 1:
        raise ValueError("Minimum changes must be a positive integer")
    idle = values["idle_seconds"]
    if type(idle) not in (int, float) or not math.isfinite(idle) or idle < 0:
        raise ValueError("Idle seconds must be finite and nonnegative")
    start, end = values["window_start"], values["window_end"]
    if start or end:
        fmt = r"(?:[01]\d|2[0-3]):[0-5]\d"
        if not all(isinstance(v, str) and re.fullmatch(fmt, v) for v in (start, end)) or start == end:
            raise ValueError("Choose two different daily window times in HH:MM")
    elif start != "" or end != "":
        raise ValueError("Use blank strings to disable the daily window")
    try:
        ZoneInfo(values["timezone"])
    except (TypeError, ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("Choose an IANA timezone, e.g. Asia/Tokyo") from exc
    return values


def _in_window(cfg, now):
    start, end = cfg["window_start"], cfg["window_end"]
    if not start:
        return True
    local = datetime.fromtimestamp(now, ZoneInfo(cfg["timezone"])).strftime("%H:%M")
    return start <= local < end if start < end else local >= start or local < end


def _initial():
    return dict(policy=DEFAULT.copy(), pending={}, recent=[], running=None, manual=False,
                changed_at=0, retry_at=0, failures=0, last_error="",
                last_result={}, completed_cycles=0)


def _read(folder):
    try:
        state = json.loads((folder / "state.json").read_bytes())
        if "observed" in state and (folder / "sources.json").exists():
            state.pop("observed")
        return state
    except FileNotFoundError:
        return _initial()


def _write(file, data):
    from moc_ram import encode, ensure_dir
    from moc_sleep_generation import _write as atomic_bytes
    ensure_dir(file.parent)
    atomic_bytes(file, encode(data))


@contextmanager
def _transaction(folder):
    from moc_ram import ensure_dir
    ensure_dir(folder)
    with (folder / "state.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield _read(folder)


def _version(path):
    try:
        st = path.stat()
        return [st.st_ino, st.st_ctime_ns, st.st_size]
    except FileNotFoundError:
        return None


def _commit_source(name):
    # A router release's pointer is its commit. Staging binary payloads alone cannot
    # schedule a consolidation, and one atomic pointer swap counts only once.
    return not (name.startswith(("public-binding/", "offer-scope/", "retail-context/"))
                and name.endswith(".bin"))


def _sources(path, check=None):
    from moc_sleep_generation import _source_files
    result = {}
    for i, p in enumerate(_source_files(path)):
        if check is not None and i % 128 == 0:
            check()
        name = str(p.relative_to(path))
        if _commit_source(name) and (version := _version(p)):
            result[name] = version
    # These indexes schedule a scan after a durable lesson. Their domain executors
    # own the data, so they remain outside the packed numerical serving image.
    indexes = chain((path / "explanations-v1/state.bin",), path.glob("teaching-v1/claims/*/index.bin"))
    for i, file in enumerate(indexes):
        if check is not None and i % 128 == 0:
            check()
        if version := _version(file):
            result[str(file.relative_to(path))] = version
    return result


def _id(obj):
    return sha256(json.dumps(obj, separators=(",", ":")).encode()).hexdigest()


def _add(s, key, reason):
    running = s["running"]
    if key in s["recent"] or key in s["pending"] or (running and key in running["events"]):
        return False
    s["pending"][key] = reason
    s["changed_at"] = time.time()
    return True


def _reconcile(path, s, check=None):
    """Recover changed file versions left between a checkpoint and its notification."""
    current = _sources(path, check)
    try:
        saved = json.loads((path / DIRECTORY / "sources.json").read_bytes())
        migrating = False
    except FileNotFoundError:
        saved = s.pop("observed", None)
        migrating = True
    old = None if saved is None else {k: v for k, v in saved.items() if _commit_source(k)}
    if current == old:
        return current if migrating else None
    if old is not None:
        for name in old.keys() | current.keys():
            if old.get(name) != current.get(name):
                _add(s, _id([name, current.get(name)]), f"Recovered checkpoint change: {name}")
    return current


def _save(folder, s, manifest=None):
    # Advance the source baseline only after its recovered events are durable.
    _write(folder / "state.json", s)
    if manifest is not None:
        _write(folder / "sources.json", manifest)


@lru_cache(maxsize=128)
def _volatile(path):
    key = sha256(os.fsencode(path)).hexdigest()[:32]
    return Path("/dev/shm") / f"anpm-sleep-{os.getuid()}" / key


def _birth(pid):
    try:
        # /proc stat field 22. The process name can include spaces and parentheses.
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except FileNotFoundError:
        return None


class _Unavailable:
    def __init__(self, path, exc):
        pid = os.getpid()
        self.file = path / DIRECTORY / "foreground-unavailable" / f"{pid}-{_birth(pid)}"
        try:
            _write(self.file, {"reason": str(exc)})
        except OSError:
            logging.exception("Sleep cannot record its foreground inhibition for %s; inspect storage", path)
        logging.error("Foreground monitoring unavailable for %s; this process inhibits sleep: %s", path, exc)

    def mark(self, delta):
        pass

    def close(self):
        self.file.unlink(missing_ok=True)


def _inhibited(path):
    for file in (path / DIRECTORY / "foreground-unavailable").glob("[0-9]*-*"):
        pid, version = file.name.split("-", 1)
        if _birth(pid) == version:
            return True
        file.unlink(missing_ok=True)
    return False


class _Marker:
    def __init__(self, path):
        folder = _volatile(path)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        # A unique name also isolates a new process that reuses a dead process's PID.
        file = folder / f"{os.getpid()}-{uuid4().hex}"
        self.fd = file.open("xb+")
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX)
            self.fd.truncate(MARK.size)
            self.data = mmap.mmap(self.fd.fileno(), MARK.size)
        except BaseException:
            self.fd.close()
            file.unlink(missing_ok=True)
            raise
        self.depth = 0

    def mark(self, delta):
        self.depth += delta
        bits = time.monotonic_ns() | (BUSY if self.depth else 0)
        MARK.pack_into(self.data, 0, bits)

    def close(self):
        # Keep the last activity time in one volatile word after a normal process exit.
        path = Path(self.fd.name)
        bits, = MARK.unpack_from(self.data)
        stamp = time.monotonic_ns() if bits & BUSY else bits
        try:
            with (path.parent / ".last").open("a+b") as out:
                fcntl.flock(out, fcntl.LOCK_EX)
                old = os.pread(out.fileno(), MARK.size, 0)
                if not old or MARK.unpack(old)[0] < stamp:
                    out.seek(0)
                    out.truncate()
                    out.write(MARK.pack(stamp))
                    out.flush()
            path.unlink(missing_ok=True)
        finally:
            self.data.close()
            self.fd.close()


@contextmanager
def activity(path):
    """One cached RAM word per serving process. Foreground requests never wait for sleep."""
    if not enabled(path):
        yield
        return
    path = _store(path)
    key = (path, os.getpid())
    with LOCK:
        marker = MARKERS.get(key)
        if marker is None:
            try:
                marker = _Marker(path)
            except OSError as exc:
                marker = _Unavailable(path, exc)
            MARKERS[key] = marker
        marker.mark(1)
    try:
        yield
    finally:
        with LOCK:
            marker.mark(-1)


def _foreground(path):
    latest, busy = 0, False
    folder = _volatile(path)
    for file in folder.glob("[0-9]*-*"):
        try:
            with file.open("rb") as fd:
                raw = fd.read(MARK.size)
                if len(raw) != MARK.size:
                    continue
                bits, = MARK.unpack(raw)
                latest = max(latest, bits & ~BUSY)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    busy |= bool(bits & BUSY)
                else:
                    # Keep a finished client's timestamp through its idle period.
                    if time.monotonic_ns() - (bits & ~BUSY) > 86400 * 10**9:
                        file.unlink(missing_ok=True)
        except FileNotFoundError:
            continue
    try:
        with (folder / ".last").open("rb") as fd:
            fcntl.flock(fd, fcntl.LOCK_SH)
            raw = fd.read(MARK.size)
            if len(raw) == MARK.size:
                latest = max(latest, MARK.unpack(raw)[0])
    except FileNotFoundError:
        pass
    return busy, latest


def _pending(s):
    return len(s["pending"]) + (len(s["running"]["events"]) if s["running"] else 0)


def _phase(path, s, now=None, foreground=None):
    now = time.time() if now is None else now
    manual = s["manual"] or bool(s["running"] and s["running"]["manual"])
    cfg = s["policy"]
    if not manual:
        if cfg["mode"] == "manual":
            return "manual"
        if _pending(s) < cfg["min_changes"] and not s["running"]:
            return "waiting for changes"
    if s["retry_at"] > now:
        return "retry scheduled"
    if not manual and not _in_window(cfg, now):
        return "outside window"
    if _inhibited(path):
        return "foreground monitor unavailable"
    busy, latest = foreground if foreground is not None else _foreground(path)
    if busy:
        return "foreground active"
    if not manual and min(now - s["changed_at"], time.monotonic() - latest / 1e9) < cfg["idle_seconds"]:
        return "waiting for idle"
    return "ready"


def _should_watch(s):
    return (s["manual"] or bool(s["running"] and s["running"]["manual"]) or
            (s["policy"]["mode"] == "automatic" and
             (bool(s["running"]) or len(s["pending"]) >= s["policy"]["min_changes"])))


def _wake(path):
    try:
        fd = os.open(_volatile(path) / "wake.fifo", os.O_WRONLY | os.O_NONBLOCK)
    except OSError:
        return  # Worker may still be starting.
    try:
        os.write(fd, b"w")
    except (BlockingIOError, BrokenPipeError):
        pass
    finally:
        os.close(fd)


def _wait_for_wake(fd, delay):
    if fd is None:
        time.sleep(min(POLL, delay))
    elif select.select([fd], [], [], delay)[0]:
        os.read(fd, 65536)


def _reap(child, path):
    code = child.wait()
    if not code or not enabled(path):
        return
    folder = path / DIRECTORY
    if not folder.is_dir():
        return
    try:
        with _transaction(folder) as s:
            if not _should_watch(s):
                return
            with (folder / "worker.lock").open("ab") as owner:
                try:
                    fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return  # Another client already resumed this worker.
            if s["running"]:
                s["running"]["executing"] = False
            s["last_error"] = f"Sleep worker exited with status {code}; its job is recoverable"
            delay = _backoff(s)
            _write(folder / "state.json", s)
        time.sleep(delay)
        if folder.is_dir():
            with _transaction(folder) as s:
                _kick(path, s)
    except OSError:
        logging.exception("Could not resume interrupted sleep for %s", path)


def _kick(path, s):
    """Called only inside the state transaction. The same lock orders worker exit."""
    if not _should_watch(s):
        _wake(path)
        return
    with (path / DIRECTORY / "worker.lock").open("ab") as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            _wake(path)
            return
        child = subprocess.Popen([sys.executable, __file__, "--worker", str(path), str(fd.fileno())],
                         pass_fds=(fd.fileno(),), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        threading.Thread(target=_reap, args=(child, path), name="sleep-reaper", daemon=True).start()


def policy(path):
    return _read(_store(path) / DIRECTORY)["policy"]


def configure(path, **changes):
    if not enabled(path):
        raise ValueError("Sleep is disabled for this store")
    path = _store(path)
    folder = path / DIRECTORY
    settle_notifications(path)
    with _transaction(folder) as s:
        s["policy"] = _validate({**s["policy"], **changes})
        _save(folder, s, _reconcile(path, s))
        _kick(path, s)
        return s["policy"]


def prepare(path):
    """Establish a recovery baseline before the first durable mutation, including raw stores."""
    if not enabled(path):
        return
    path = _store(path)
    folder = path / DIRECTORY
    manifest = folder / "sources.json"
    if manifest.is_file():
        return
    with _transaction(folder) as s:
        if not manifest.is_file():
            _save(folder, s, _reconcile(path, s))


def _commit_events(path, events):
    folder = path / DIRECTORY
    with _transaction(folder) as s:
        # Each real file is already journalled by the checkpoint writer. Ordinary batches
        # read the bounded policy/queue state, never the full learned-source manifest.
        baseline = None if (folder / "sources.json").is_file() else _sources(path)
        added = False
        for key, reason in events.items():
            added |= _add(s, key, reason)
        if added or baseline is not None:
            _save(folder, s, baseline)
        _kick(path, s)


def _report(path, q):
    while True:
        with LOCAL:
            if not LOCAL.wait_for(lambda: q["events"], timeout=5):
                # An idle temporary store holds no waiter or queue in this process.
                if not q["error"]:
                    QUEUES.pop(path, None)
                q["active"] = False
                return
            if q["urgent"] <= q["done"]:
                LOCAL.wait_for(lambda: q["urgent"] > q["done"], timeout=BATCH_DELAY)
            events, ticket = q["events"], q["sent"]
            q["events"] = {}
        try:
            _commit_events(path, events)
            error = ""
        except Exception as exc:
            # The durable source is still recoverable on resume. Keep process-local errors
            # observable by callers of the explicit synchronization barrier.
            error = f"{type(exc).__name__}: {exc}"
        with LOCAL:
            q.update(done=ticket, error=error)
            LOCAL.notify_all()


def _enqueue(path, key, reason):
    with LOCAL:
        q = QUEUES.get(path)
        if q is None or q["pid"] != os.getpid():
            q = QUEUES[path] = dict(pid=os.getpid(), sent=0, done=0, urgent=0, events={}, error="", active=False)
        if not q["active"]:
            q["active"] = True
            threading.Thread(target=_report, args=(path, q), daemon=True,
                             name="sleep-notifications").start()
        q["sent"] += 1
        q["events"][key] = reason
        LOCAL.notify_all()


def settle_notifications(path, timeout=None):
    """Flush this process's queued checkpoint observations. Other processes own their queues."""
    path = _store(path)
    with LOCAL:
        q = QUEUES.get(path)
        if not q or q["pid"] != os.getpid():
            return
        target = q["sent"]
        q["urgent"] = target
        LOCAL.notify_all()
        if not LOCAL.wait_for(lambda: q["done"] >= target, timeout=timeout):
            raise TimeoutError("Sleep notifications did not settle")
        if q["error"]:
            raise OSError(q["error"])


def notify(path, reason, event_id=None):
    """The source checkpoint is durable already. Publishing its version to sleep is asynchronous."""
    if not enabled(path):
        return
    path = _store(path)
    if event_id is not None:
        candidate = Path(str(event_id))
        candidate = candidate if candidate.is_absolute() else path / candidate
        if candidate.is_relative_to(path) and (version := _version(candidate)):
            key = _id([str(candidate.relative_to(path)), version])
            _enqueue(path, key, str(reason))
            return
    # Opaque events have no independent recoverable checkpoint, so sync their small journal.
    key = _id([str(reason), str(event_id) if event_id is not None else uuid4().hex])
    _commit_events(path, {key: str(reason)})


def resume(path):
    if not enabled(path):
        return
    path = _store(path)
    folder = path / DIRECTORY
    settle_notifications(path)
    with _transaction(folder) as s:
        manifest = _reconcile(path, s)
        if manifest is not None:
            _save(folder, s, manifest)
        _kick(path, s)


def request(path):
    if not enabled(path):
        raise ValueError("Sleep is disabled for this store")
    path = _store(path)
    folder = path / DIRECTORY
    settle_notifications(path)
    with _transaction(folder) as s:
        manifest = _reconcile(path, s)
        changed = manifest is not None
        retry = s["retry_at"] > time.time() and not (s["running"] and s["running"].get("executing"))
        if retry:
            # An explicit retry reuses the durable job and rechecks foreground and RAM gates.
            s["retry_at"] = 0
            changed = True
        if not s["manual"] and not (s["running"] and s["running"]["manual"]):
            if s["running"]:
                s["running"]["manual"] = True
            else:
                s["manual"] = True
            changed = True
        if retry and s["running"] and s["pending"] and not s["manual"]:
            # A manual retry also covers changes queued before this click. Keep
            # them separate, since an interrupted batch might already have a receipt.
            s["manual"] = True
            changed = True
        if changed:
            _save(folder, s, manifest)
        _kick(path, s)
    return status(path)


def status(path):
    path = _store(path)
    on = enabled(path)
    if on:
        settle_notifications(path)
    s = _read(path / DIRECTORY)
    phase = _phase(path, s) if on else "disabled"
    if s["running"] and s["running"].get("executing") and phase == "ready":
        phase = "running"
    return dict(enabled=on, phase=phase, pending=_pending(s),
                manual_pending=s["manual"] or bool(s["running"] and s["running"]["manual"]),
                last_result=s["last_result"], last_error=s["last_error"],
                retry_at=s["retry_at"], completed_cycles=s["completed_cycles"])


def wait(path, timeout=120):
    """Wait for all queued changes including a manual zero-change pass."""
    resume(path)
    end = time.monotonic() + timeout
    while time.monotonic() <= end:
        info = status(path)
        if not info["pending"] and not info["manual_pending"]:
            return True
        time.sleep(min(POLL, max(0, end - time.monotonic())))
    return False


class ForegroundPriority(RuntimeError):
    """A serving request started while a sleep candidate was under examination."""


def _execute(path, activity_at_start):
    from moc_ram_guard import guarded_training
    from moc_sleep_cycle import run_cycle

    def check():
        busy, recent = _foreground(path)
        if _inhibited(path) or busy or recent > activity_at_start:
            raise ForegroundPriority("A foreground request took priority")
        return guard.check()

    with guarded_training() as guard:
        check()
        folder = path / DIRECTORY
        with _transaction(folder) as s:
            manifest = _reconcile(path, s, check)
            if manifest is not None:
                _save(folder, s, manifest)
            job = s["running"]
        options = {"component_journal": folder / "runs" / (job["id"] + ".preparing")} if job else {}
        return run_cycle(path, check=check, **options)


def _finish(folder, s, result, receipt):
    job = s["running"]
    s["recent"] = (s["recent"] + list(job["events"]))[-1024:]
    s["completed_cycles"] += 1
    # Full candidate scores remain on SSD. The viewer reads the decision and evidence path.
    s["last_result"] = {key: value for key, value in result.items() if key != "candidates"}
    component = result.get("component_consolidation")
    if component:
        # The immutable experiment receipt retains every timing sample.
        summary = {k: v for k, v in component.items() if k != "candidates"}
        rows = component.get("candidates", ())
        summary["candidates"] = [{k: v for k, v in row.items() if k not in ("program", "samples_us", "confirmation")}
                                 for row in rows]
        s["last_result"]["component_consolidation"] = summary
        if component.get("published") and component.get("checkpoint_sha256"):
            # Count learned content once. A physical rewrite with the same learned
            # meaning must not schedule another sleep on the next reconciliation.
            name = component["contract_id"] + ".apm"
            target = folder.parent / name
            version = _version(target)
            if (version and sha256(target.read_bytes()).hexdigest() == component["checkpoint_sha256"]
                    and _version(target) == version):
                manifest = folder / "sources.json"
                sources = json.loads(manifest.read_bytes()) if manifest.is_file() else {}
                sources[name] = version
                # A process may have reconciled the installed bytes after an
                # interrupted publication and before we recovered its receipt.
                s["pending"].pop(_id([name, version]), None)
                _write(manifest, sources)
    s["last_result"].update(receipt=str(receipt), completed_at=time.time(),
                            changes=len(job["events"]), trigger="manual" if job["manual"] else "automatic")
    s.update(running=None, last_error="", retry_at=0, failures=0)
    _write(folder / "state.json", s)
    receipt.with_suffix(".preparing").unlink(missing_ok=True)


def _backoff(s):
    s["failures"] += 1
    delay = min(3600, 30 * 2 ** min(s["failures"] - 1, 7))
    s["retry_at"] = time.time() + delay
    return delay


def _worker(path, owner):
    folder = path / DIRECTORY
    fd = None
    try:
        os.nice(10)
        try:
            signal = _volatile(path) / "wake.fifo"
            signal.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                os.mkfifo(signal, mode=0o600)
            except FileExistsError:
                pass
            fd = os.open(signal, os.O_RDWR | os.O_NONBLOCK)
        except OSError:
            # The durable foreground inhibitor still applies if tmpfs is unavailable.
            pass
        while True:
            task = None
            with _transaction(folder) as s:
                job = s["running"]
                if job:
                    receipt = folder / "runs" / (job["id"] + ".json")
                    if receipt.is_file():
                        _finish(folder, s, json.loads(receipt.read_bytes()), receipt)
                        job = None
                if not _should_watch(s):
                    # Release worker ownership before a waiting notifier acquires state.lock.
                    os.close(owner)
                    owner = None
                    return
                foreground = _foreground(path)
                phase = _phase(path, s, foreground=foreground)
                delay = POLL
                if phase == "outside window":
                    delay = 60 - time.time() % 60
                elif phase == "retry scheduled":
                    delay = max(POLL, s["retry_at"] - time.time())
                if phase == "ready":
                    # Capture the timestamp first, then check both the busy bit and timestamp
                    # in _execute. An entire fast request between these checks still wins.
                    busy, seen = foreground
                    if not busy:
                        if not job:
                            job = dict(id=uuid4().hex, events=s["pending"], manual=s["manual"])
                            s.update(running=job, pending={}, manual=False)
                        job["executing"] = True
                        _write(folder / "state.json", s)
                        task = job["id"], seen
            if task is None:
                _wait_for_wake(fd, delay)
                continue

            job_id, seen = task
            receipt = folder / "runs" / (job_id + ".json")
            try:
                result = _execute(path, seen)
                _write(receipt, result)
            except Exception as exc:
                with _transaction(folder) as s:
                    s["running"]["executing"] = False
                    s["last_error"] = f"{type(exc).__name__}: {exc}"
                    if isinstance(exc, ForegroundPriority):
                        # Foreground already has the CPU. Resume once its idle gate reopens.
                        s["retry_at"] = time.time() + POLL
                    else:
                        _backoff(s)
                    _write(folder / "state.json", s)
                continue
            with _transaction(folder) as s:
                _finish(folder, s, result, receipt)
                if not _should_watch(s):
                    os.close(owner)
                    owner = None
                    return
    finally:
        if fd is not None:
            os.close(fd)
        if owner is not None:
            os.close(owner)


@atexit.register
def _close_local():
    for path in list(QUEUES):
        try:
            settle_notifications(path, timeout=2)
        except OSError:
            pass
    for marker in MARKERS.values():
        try:
            marker.close()
        except OSError as exc:
            logging.warning("Could not close a sleep activity marker: %s", exc)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        _worker(_store(sys.argv[2]), int(sys.argv[3]))
    else:
        raise SystemExit("Use the desktop Training sleep controls or the moc_auto_sleep Python API.")
