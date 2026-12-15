"""Thin Python FFI bridge to canonical C++20 libanpm_store.so."""
import atexit
from contextlib import contextmanager
import ctypes as C
import errno as _errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import threading
from typing import NamedTuple
import weakref

from moc_learning_events import before_commit, committed
from moc_graph_codec import (EXPRESSION as SCHEMA, NAMES as OPS, layout, node_encoding,
                             pack_graph, shared_table_bytes, unpack_graph)
from moc_native_store import (COMMIT_HOOK, FSYNC_DIR_HOOK, FSYNC_FD_HOOK, StoreHooks,
                              lib, raise_native, take_bytes, take_json, take_string, to_json_bytes)

HDR = struct.Struct("<8s5I")
WORD = struct.Struct("<I")
PAIR = struct.Struct("<II")
OLD_MAGIC = b"ANPMram1"
MAGIC = b"ANPMram2"
POLICIES = ("always", "batch", "manual")


def encode(value):
    return to_json_bytes(value)


def read_v1_graph(codes, wires):
    cb, wb = bytes(codes), bytes(wires)
    out = C.c_void_p()
    if lib().anpm_graph_read_v1(cb, len(cb), wb, len(wb), C.byref(out)) < 0:
        raise_native()
    return take_json(out)


def pack_evidence(value):
    out_p, out_n = C.c_void_p(), C.c_size_t()
    if lib().anpm_store_evidence_pack(to_json_bytes(value), C.byref(out_p), C.byref(out_n)) < 0:
        raise_native()
    return take_bytes(out_p, out_n)


def evidence_fields(payload):
    raw = bytes(payload)
    out = C.c_void_p()
    if lib().anpm_store_evidence_unpack(raw, len(raw), C.byref(out)) < 0:
        raise_native()
    return take_json(out)


def numeric_receipt_qualified(evidence):
    rc = lib().anpm_store_numeric_qualified(to_json_bytes(evidence))
    if rc < 0:
        raise_native()
    return rc == 1


def executable_fields(record):
    if record.nodes:
        graph = unpack_graph(record.nodes, record.edges)
        return {"graph": graph, "program": [node["op"] for node in graph["nodes"]]}
    return {"program": json.loads(record.program)}


class Resident(NamedTuple):
    program: bytes
    nodes: bytes
    edges: bytes
    numeric_qualified: bool

    @classmethod
    def from_packed(cls, record):
        return cls(record.program, record.nodes, record.edges,
                   numeric_receipt_qualified(evidence_fields(record.provenance)))


class Packed(NamedTuple):
    contract: bytes
    program: bytes
    provenance: bytes
    nodes: bytes
    edges: bytes

    def public(self, *, include_evidence=True):
        return {**executable_fields(self), "contract": json.loads(self.contract),
                "provenance": evidence_fields(self.provenance) if include_evidence else {}}

    def serialize(self):
        body = HDR.pack(MAGIC, *(len(v) for v in self)) + b"".join(self)
        return body + hashlib.sha256(body).digest()

    @classmethod
    def read(cls, file, key):
        out = C.c_void_p()
        hex_key = key.hex() if isinstance(key, (bytes, bytearray)) else str(key)
        if lib().anpm_store_checkpoint_read(os.fsencode(file), hex_key.encode("ascii"), C.byref(out)) < 0:
            raise_native()
        d = take_json(out)
        return cls(
            bytes.fromhex(d["contract_hex"]),
            bytes.fromhex(d["program_hex"]),
            bytes.fromhex(d["provenance_hex"]),
            bytes.fromhex(d["nodes_hex"]),
            bytes.fromhex(d["edges_hex"]),
        )


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_dir(path):
    path = Path(path)
    if path.is_dir():
        return
    ensure_dir(path.parent)
    path.mkdir(exist_ok=True)
    fsync_dir(path.parent)


_ORIG_FSYNC_DIR = fsync_dir
_ORIG_OS_FSYNC = os.fsync
_pending_stores = set()
_pending_lock = threading.Lock()


@COMMIT_HOOK
def _DEFAULT_BEFORE(_ctx, store_b, _reason, _path):
    before_commit(Path(os.fsdecode(store_b)))


@COMMIT_HOOK
def _DEFAULT_AFTER(_ctx, store_b, reason_b, path_b):
    committed(Path(os.fsdecode(store_b)), reason_b.decode("utf-8"), Path(os.fsdecode(path_b)))


_BASE_HOOKS = StoreHooks(_DEFAULT_BEFORE, _DEFAULT_AFTER, FSYNC_FD_HOOK(0), FSYNC_DIR_HOOK(0), None)


@atexit.register
def flush_pending_stores():
    with _pending_lock:
        stores = tuple(_pending_stores)
    for store in stores:
        if store._process == os.getpid():
            try:
                store.flush()
            except (OSError, ValueError) as exc:
                print(f"ANPM could not flush {store.path}: {exc}", file=sys.stderr)


def validate_policies(overrides):
    if overrides is None:
        return {}
    if not isinstance(overrides, dict) or any(
        not isinstance(k, str) or not k or v not in POLICIES for k, v in overrides.items()
    ):
        raise ValueError("Invalid ANPM checkpoint policy override")
    return dict(overrides)


class RamAdmissions:
    """Thin Python adapter owning a canonical C++20 anpm_store handle."""

    def __init__(self, directory, *, budget_bytes=64 * 1024 * 1024, sync_policy="always", batch_size=16,
                 root_policies=None, operation_policies=None):
        if sync_policy not in POLICIES or budget_bytes < 0 or batch_size < 1:
            raise ValueError("Invalid ANPM memory budget, checkpoint policy or batch size")
        self.path = Path(directory).expanduser().resolve()
        self.sync_policy = sync_policy
        self.budget_bytes = budget_bytes
        self.batch_size = batch_size
        self.root_policies = validate_policies(root_policies)
        self.operation_policies = validate_policies(operation_policies)
        self._process = os.getpid()
        self._lock = threading.RLock()
        dll = lib()
        handle = dll.anpm_store_open(
            os.fsencode(self.path),
            budget_bytes,
            sync_policy.encode("ascii"),
            batch_size,
            to_json_bytes(self.root_policies) if self.root_policies else None,
            to_json_bytes(self.operation_policies) if self.operation_policies else None,
        )
        if not handle:
            raise_native()
        self._handle = handle
        self._finalizer = weakref.finalize(self, dll.anpm_store_close, handle)
        self._finalizer.atexit = False
        dll.anpm_store_set_hooks(self._handle, C.byref(_BASE_HOOKS))

    @contextmanager
    def _io_hooks_if_patched(self):
        patched_fd = os.fsync is not _ORIG_OS_FSYNC
        patched_dir = fsync_dir is not _ORIG_FSYNC_DIR
        if not patched_fd and not patched_dir:
            yield []
            return
        captured = []

        @FSYNC_FD_HOOK
        def cb_fd(_ctx, fd):
            try:
                os.fsync(fd)
                return 0
            except Exception as exc:
                captured.append(exc)
                return -1

        @FSYNC_DIR_HOOK
        def cb_dir(_ctx, path_b):
            try:
                fsync_dir(Path(os.fsdecode(path_b)))
                return 0
            except Exception as exc:
                captured.append(exc)
                return -1

        hooks = StoreHooks(
            _DEFAULT_BEFORE,
            _DEFAULT_AFTER,
            cb_fd if patched_fd else FSYNC_FD_HOOK(0),
            cb_dir if patched_dir else FSYNC_DIR_HOOK(0),
            None,
        )
        dll = lib()
        dll.anpm_store_set_hooks(self._handle, C.byref(hooks))
        try:
            yield captured
        finally:
            dll.anpm_store_set_hooks(self._handle, C.byref(_BASE_HOOKS))

    @property
    def checkpoint_errors(self):
        out = C.c_void_p()
        if lib().anpm_store_checkpoint_errors(self._handle, C.byref(out)) < 0:
            raise_native()
        return take_json(out)

    @property
    def _retained(self):
        return self.measure()["entry_budget_used_bytes"]

    def policy_for(self, context):
        root = context.get("domain", "")
        operation = root + "." + context.get("operation", "")
        return self.operation_policies.get(operation, self.root_policies.get(root, self.sync_policy))

    def _file(self, key):
        return self.path / ((key.hex() if isinstance(key, (bytes, bytearray)) else key) + ".apm")

    @staticmethod
    def _weight(key, rec):
        return sys.getsizeof(key) + sys.getsizeof(rec) + sum(sys.getsizeof(v) for v in rec if isinstance(v, bytes) and v)

    @staticmethod
    def _digest_key(digest):
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("Invalid contract digest")
        key = bytes.fromhex(digest)
        if len(key) != 32 or key.hex() != digest:
            raise ValueError("Invalid contract digest")
        return key

    @contextmanager
    def _exclusive(self):
        ensure_dir(self.path)
        with (self.path / ".admit.lock").open("ab") as fd:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield

    @contextmanager
    def _read_lock(self):
        try:
            lock = (self.path / ".admit.lock").open("rb")
        except FileNotFoundError:
            if next(self.path.glob("*.apm"), None) is None:
                yield False
                return
            lock = (self.path / ".admit.lock").open("ab")
        with lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            yield True

    def read_auxiliary(self, category, identity, loader, *, single_version=False):
        if not isinstance(category, str) or not category or not isinstance(identity, bytes) or len(identity) != 32:
            raise ValueError("Expected an auxiliary category and binary SHA-256 identity")
        dll = lib()
        out_p, out_n = C.c_void_p(), C.c_size_t()
        rc = dll.anpm_store_aux_get(self._handle, category.encode("utf-8"), identity,
                                    C.byref(out_p), C.byref(out_n))
        if rc < 0:
            raise_native()
        if rc == 1:
            return take_bytes(out_p, out_n)
        data = loader()
        if not isinstance(data, bytes):
            raise ValueError("Auxiliary loader must return verified immutable bytes")
        if dll.anpm_store_aux_put(self._handle, category.encode("utf-8"), identity,
                                  data, len(data), 1 if single_version else 0) < 0:
            raise_native()
        return data

    def flush(self, context=None):
        flushed = C.c_int(0)
        ctx_b = to_json_bytes(context) if context is not None else None
        with self._io_hooks_if_patched() as captured:
            rc = lib().anpm_store_flush(self._handle, ctx_b, C.byref(flushed))
        if captured:
            raise captured[0]
        if rc < 0:
            raise_native()
        if self.measure()["pending_records"] == 0:
            with _pending_lock:
                _pending_stores.discard(self)
        if flushed.value and (self.path / "dendrite-training").is_dir():
            from moc_dendrite_handoff import resume
            resume(self)

    def release_checkpointed(self, keys):
        hex_keys = [k.hex() if isinstance(k, (bytes, bytearray)) else str(k) for k in keys]
        released = C.c_int(0)
        if lib().anpm_store_release_checkpointed(self._handle, to_json_bytes(hex_keys), C.byref(released)) < 0:
            raise_native()
        return released.value

    def inspect_packed(self, context):
        out = C.c_void_p()
        rc = lib().anpm_store_inspect_packed(self._handle, to_json_bytes(context), C.byref(out))
        if rc < 0:
            raise_native()
        if rc == 0:
            return None
        d = take_json(out)
        return Packed(
            bytes.fromhex(d["contract_hex"]),
            bytes.fromhex(d["program_hex"]),
            bytes.fromhex(d["provenance_hex"]),
            bytes.fromhex(d["nodes_hex"]),
            bytes.fromhex(d["edges_hex"]),
        )

    def metadata_residency(self, context):
        out = C.c_void_p()
        rc = lib().anpm_store_metadata_residency(self._handle, to_json_bytes(context), C.byref(out))
        if rc < 0:
            raise_native()
        if rc == 0:
            return None
        return take_string(out)

    def lookup_id(self, digest, *, include_evidence=True):
        self._digest_key(digest)
        out = C.c_void_p()
        rc = lib().anpm_store_lookup_id(self._handle, digest.encode("ascii"),
                                        1 if include_evidence else 0, C.byref(out))
        if rc < 0:
            raise_native()
        return take_json(out) if rc == 1 else None

    def lookup_execution(self, context):
        out = C.c_void_p()
        rc = lib().anpm_store_lookup_execution(self._handle, to_json_bytes(context), C.byref(out))
        if rc < 0:
            raise_native()
        return take_json(out) if rc == 1 else None

    def lookup_execution_id(self, digest):
        self._digest_key(digest)
        out = C.c_void_p()
        rc = lib().anpm_store_lookup_execution_id(self._handle, digest.encode("ascii"), C.byref(out))
        if rc < 0:
            raise_native()
        return take_json(out) if rc == 1 else None

    def lookup(self, context):
        out = C.c_void_p()
        rc = lib().anpm_store_lookup(self._handle, to_json_bytes(context), C.byref(out))
        if rc < 0:
            raise_native()
        return take_json(out) if rc == 1 else None

    def admit(self, context, program, evidence, *, graph=None):
        if not isinstance(context, dict) or not isinstance(evidence, dict):
            raise ValueError("Invalid record fields")
        out = C.c_void_p()
        graph_b = to_json_bytes(graph) if graph is not None else None
        with self._io_hooks_if_patched() as captured:
            rc = lib().anpm_store_admit(
                self._handle, to_json_bytes(context), to_json_bytes(program),
                to_json_bytes(evidence), graph_b, C.byref(out)
            )
        if captured:
            raise captured[0]
        if rc < 0:
            raise_native()
        if self.policy_for(context) != "always" and self.measure()["pending_records"] > 0:
            with _pending_lock:
                _pending_stores.add(self)
        return take_json(out)

    def iter_records(self, *, include_evidence=True):
        yield from self.records(include_evidence=include_evidence)

    def records(self, *, include_evidence=True):
        out = C.c_void_p()
        if lib().anpm_store_records(self._handle, 1 if include_evidence else 0, C.byref(out)) < 0:
            raise_native()
        return take_json(out)

    def snapshot(self, *, include_evidence=True, scene_disk=False):
        out = C.c_void_p()
        if lib().anpm_store_snapshot(
            self._handle, 1 if include_evidence else 0, 1 if scene_disk else 0, C.byref(out)
        ) < 0:
            raise_native()
        d = take_json(out)
        return d["records"], d["measure"]

    def measure(self, *, scene_disk=False):
        out = C.c_void_p()
        if lib().anpm_store_measure(self._handle, 1 if scene_disk else 0, C.byref(out)) < 0:
            raise_native()
        return take_json(out)
