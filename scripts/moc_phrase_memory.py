"""Store-scoped phrase lessons. Only SHA-256 keys and one-byte decisions enter the serving index."""
from concurrent.futures import ThreadPoolExecutor, wait as wait_futures
from contextlib import contextmanager
from contextvars import ContextVar
import fcntl
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading

from moc_curriculum import utc, write_durable
from moc_learning_events import before_commit, committed
from moc_ram import encode, ensure_dir, fsync_dir
from moc_ram_guard import guarded_training


LABELS = (None, "GT", "GE", "LT", "LE")
WIDTH = 33
MAGIC = b"ANPMphr1"
_guard = ContextVar("phrase_worker_guard", default=None)
_jobs = {}
_lock = threading.RLock()
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="anpm-phrase")


def _directory(store_path):
    return Path(getattr(store_path, "path", store_path)).expanduser().resolve() / "phrase-lessons-v1"


def _key(context_key, cue):
    if not all(isinstance(v, str) and v.strip() for v in (context_key, cue)):
        raise ValueError("Phrase lessons require a nonempty context and cue")
    return hashlib.sha256(encode([context_key, cue])).digest()


@contextmanager
def _edit(directory):
    ensure_dir(directory)
    with (directory / "index.lock").open("ab") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield


def _decode_index(raw):
    data = raw[len(MAGIC):-32]
    if (len(raw) < len(MAGIC) + 32 or not raw.startswith(MAGIC) or len(data) % WIDTH or
            hashlib.sha256(raw[:-32]).digest() != raw[-32:]):
        raise ValueError("Invalid phrase index header or checksum")
    previous = b""
    for offset in range(0, len(data), WIDTH):
        key = data[offset:offset + 32]
        if key <= previous or data[offset + 32] >= len(LABELS):
            raise ValueError("Invalid phrase index record")
        previous = key
    return data


@lru_cache(maxsize=8)
def _load_generation(path, signature):
    return _decode_index(path.read_bytes())


def _index(directory):
    path = directory / "bindings.bin"
    try:
        info = path.stat()
    except FileNotFoundError:
        return b""
    return _load_generation(path, (info.st_ino, info.st_ctime_ns, info.st_size))


def _position(data, key):
    lo, hi = 0, len(data) // WIDTH
    while lo < hi:
        mid = (lo + hi) // 2
        offset = mid * WIDTH
        if data[offset:offset + 32] < key:
            lo = mid + 1
        else:
            hi = mid
    return lo * WIDTH


def _code(data, key):
    offset = _position(data, key)
    return data[offset + 32] if data[offset:offset + 32] == key else None


def lookup(store_path, context_key, cue):
    """Read the compact decision without opening an observation or an audit receipt (C++20 libanpm_engine.so)."""
    if isinstance(context_key, str) and isinstance(cue, str):
        import ctypes as _C
        from moc_native_engine import lib as _eng_lib, take_json
        out = _C.c_void_p()
        rc = _eng_lib().anpm_phrase_memory_match(str(store_path).encode("utf-8"), context_key.encode("utf-8"),
                                                 cue.encode("utf-8"), _C.byref(out))
        if rc in (0, 1) and out.value:
            d = take_json(out)
            return d.get("label") if d.get("status") in ("known", "rejected") else None
    key = _key(context_key, cue)
    try:
        code = _code(_index(_directory(store_path)), key)
    except (OSError, ValueError):
        return None
    return LABELS[code] if code is not None else None


def _publish(directory, key, code):
    data = _index(directory)
    prior = _code(data, key)
    if prior is not None:
        if prior != code:
            raise ValueError("Conflicting decision for the same phrase and frame")
        return
    before_commit(directory.parent)
    offset = _position(data, key)
    body = MAGIC + data[:offset] + key + bytes([code]) + data[offset:]
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(body + hashlib.sha256(body).digest())
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temporary, directory / "bindings.bin")
            fsync_dir(directory)
        finally:
            temporary.unlink(missing_ok=True)
    _load_generation.cache_clear()
    committed(directory.parent, "Phrase binding admitted" if code else "Phrase rejection learned", directory / "bindings.bin")


def _read(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None


def _journal(directory, name, key):
    return directory / name / (key.hex() + ".json")


def _validate_receipt(row, key):
    proof = {name: value for name, value in row.items() if name != "sha256"}
    if (row.get("sha256") != hashlib.sha256(encode(proof)).hexdigest() or
            key != _key(row["context"], row["cue"]) or row["key"] != key.hex() or
            row["qualification"]["label"] != row["label"] or row["label"] not in LABELS):
        raise ValueError("Invalid phrase receipt")


def receipt(store_path, context_key, cue):
    directory, key = _directory(store_path), _key(context_key, cue)
    row = _read(_journal(directory, "receipts", key))
    if row is None:
        return _read(_journal(directory, "pending", key))
    _validate_receipt(row, key)
    if _code(_index(directory), key) is None:
        return {**row, "status": "awaiting_publication"}
    return row


def current_worker_guard():
    """The active qualification guard, also shared with the native stream callback."""
    return _guard.get()


def _qualify(guard, qualify, observation):
    token = _guard.set(guard)
    try:
        return qualify(observation)
    finally:
        _guard.reset(token)


def _work(directory, key, qualify):
    pending = _journal(directory, "pending", key)
    try:
        handle = pending.open("rb")
    except FileNotFoundError:
        return
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return  # A second process already owns this lesson.
        if not pending.exists():
            return
        job = json.load(handle)
        outcome_file = _journal(directory, "receipts", key)
        try:
            if key != _key(job["context"], job["cue"]):
                raise ValueError("Phrase job does not match its frame and cue")
            with guarded_training() as guard:
                row = _read(outcome_file)
                if row is None:
                    result = _qualify(guard, qualify, job["observation"])
                    if not isinstance(result, dict) or "label" not in result or result["label"] not in LABELS:
                        raise ValueError("Qualifier must return a supported label or a rejection")
                    label = result["label"]
                    row = {**job, "status": "admitted" if label else "rejected", "label": label,
                           "qualification": result, "completed_at": utc()}
                    row["sha256"] = hashlib.sha256(encode(row)).hexdigest()
                    ensure_dir(outcome_file.parent)
                    write_durable(outcome_file, row)
                _validate_receipt(row, key)
            with _edit(directory):
                _publish(directory, key, LABELS.index(row["label"]))
                pending.unlink()
                fsync_dir(pending.parent)
                _journal(directory, "errors", key).unlink(missing_ok=True)
        except Exception as exc:
            # Operational failures are retryable, including low-memory stops. Preserve the observation.
            path = _journal(directory, "errors", key)
            ensure_dir(path.parent)
            write_durable(path, {"at": utc(), "error": type(exc).__name__, "reason": str(exc)})


def _schedule(directory, key, qualify):
    identity = (directory, key)
    with _lock:
        if identity in _jobs:
            return
        future = _pool.submit(_work, directory, key, qualify)
        _jobs[identity] = future
        def finished(done):
            with _lock:
                _jobs.pop(identity, None)
        future.add_done_callback(finished)


def enqueue(store_path, context_key, cue, observation, qualify):
    """Durably hand off one observation; learned or rejected duplicates require no teacher work."""
    directory, key = _directory(store_path), _key(context_key, cue)
    with _edit(directory):
        code = _code(_index(directory), key)
        if code is not None:
            return {"status": "known" if code else "rejected", "key": key.hex(), "label": LABELS[code]}
        pending = _journal(directory, "pending", key)
        if pending.exists():
            status = "pending"
        else:
            ensure_dir(pending.parent)
            write_durable(pending, {"schema": "anpm.phrase-lesson.v1", "key": key.hex(), "status": "pending",
                                    "context": context_key, "cue": cue, "created_at": utc(),
                                    "observation": observation})
            status = "queued"
    _schedule(directory, key, qualify)
    return {"status": status, "key": key.hex()}


def resume(store_path, qualify):
    """Schedule previously journaled work. An idle or nonexistent store incurs no writes."""
    directory = _directory(store_path)
    count = 0
    for pending in (directory / "pending").glob("*.json"):
        try:
            key = bytes.fromhex(pending.stem)
        except ValueError:
            continue
        if len(key) == 32:
            _schedule(directory, key, qualify)
            count += 1
    return count


def wait(store_path, timeout=180):
    """Wait for local worker attempts scheduled so far; inspect stats for any retryable items."""
    directory = _directory(store_path)
    with _lock:
        futures = [future for (path, _), future in _jobs.items() if path == directory]
    return not wait_futures(futures, timeout=timeout).not_done


def stats(store_path):
    directory = _directory(store_path)
    data = _index(directory)
    decisions = data[32::WIDTH]
    errors = [p for p in (directory / "errors").glob("*.json")]
    return {"admitted": len(decisions) - decisions.count(0), "rejected": decisions.count(0),
            "pending": sum(1 for _ in (directory / "pending").glob("*.json")),
            "packed_binding_bytes": len(data), "bytes_per_decision": WIDTH,
            "receipt_bytes": sum(p.stat().st_size for p in (directory / "receipts").glob("*.json")),
            "errors": {p.stem: _read(p) for p in errors}}
