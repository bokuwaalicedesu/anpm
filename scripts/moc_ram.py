"""Packed, RAM-first admission records with atomic per-contract checkpoints on Linux."""
import atexit
import datetime as dt
import fcntl
import hashlib
import json
import os
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
import re
import struct
import sys
import tempfile
import threading
import zlib
from typing import NamedTuple


from moc_learning_events import before_commit, committed
from moc_graph_codec import (EXPRESSION as SCHEMA, NAMES as OPS, layout, node_encoding,
                             pack_graph, shared_table_bytes, unpack_graph)
HDR = struct.Struct("<8s5I")
WORD = struct.Struct("<I")
PAIR = struct.Struct("<II")
OLD_MAGIC = b"ANPMram1"
MAGIC = b"ANPMram2"


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")


def read_v1_graph(codes, wires):
    output, = WORD.unpack_from(codes)
    nodes, cursor = [], 0
    for code in codes[WORD.size:]:
        name = OPS[code]
        node = {"op": name, "inputs": []}
        if code in (2, 3):
            node.update(op="constant", value=name)
        if code >= 4:
            node["inputs"] = list(PAIR.unpack_from(wires, cursor))
            cursor += PAIR.size
        nodes.append(node)
    if cursor != len(wires):
        raise ValueError("Unused v1 operand data")
    return {"schema": SCHEMA, "output": output, "nodes": nodes}


def pack_evidence(value):
    # A marker cannot collide with a valid JSON object. Preserve small records as-is.
    raw = encode(value)
    packed = b"\x00" + zlib.compress(raw, level=1)
    return packed if len(packed) < len(raw) else raw


def evidence_fields(payload):
    if payload.startswith(b"\x00"):
        payload = zlib.decompress(payload[1:])
    return json.loads(payload)


def numeric_receipt_qualified(evidence):
    """Admission predicate used by both full teacher receipts and the resident qualification bit."""
    return (bool(evidence.get("teacher_request_id")) and bool(evidence.get("proof")) and
            bool(re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("teacher_answer_sha256", "")))) and
            bool(evidence.get("teacher_equation")))


def executable_fields(record):
    if record.nodes:
        graph = unpack_graph(record.nodes, record.edges)
        return {"graph": graph, "program": [node["op"] for node in graph["nodes"]]}
    return {"program": json.loads(record.program)}


class Resident(NamedTuple):
    """The full digest in the RAM index identifies contract, receipt and checkpoint."""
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
        raw = file.read_bytes()
        if len(raw) < HDR.size + 32 or hashlib.sha256(raw[:-32]).digest() != raw[-32:]:
            raise ValueError(f"Invalid checkpoint checksum: {file}")
        magic, *lengths = HDR.unpack_from(raw)
        if magic not in (OLD_MAGIC, MAGIC) or sum(lengths) + HDR.size + 32 != len(raw):
            raise ValueError(f"Invalid checkpoint header: {file}")
        pos, parts = HDR.size, []
        for n in lengths:
            parts.append(raw[pos:pos+n])
            pos += n
        record = cls(*parts)
        if hashlib.sha256(record.contract).digest() != key:
            raise ValueError(f"Checkpoint contract mismatch: {file}")
        try:
            if magic == OLD_MAGIC:
                nodes, edges = record.nodes, record.edges
                if nodes:
                    graph = read_v1_graph(nodes, edges)
                    nodes, edges = pack_graph(graph, [n["op"] for n in graph["nodes"]])
                record = cls(record.contract, record.program, pack_evidence(json.loads(record.provenance)), nodes, edges)
            row = record.public()
            if not isinstance(row["contract"], dict) or not isinstance(row["provenance"], dict):
                raise ValueError("Invalid record fields")
            if record.nodes:
                nodes, edges = pack_graph(row["graph"], row["program"])
                if (nodes, edges, record.program) != (record.nodes, record.edges, b""):
                    raise ValueError("Invalid binary expression")
            elif record.edges or not isinstance(row["program"], list):
                raise ValueError("Invalid procedure")
        except (IndexError, KeyError, TypeError, ValueError, struct.error, zlib.error) as exc:
            raise ValueError(f"Invalid checkpoint payload: {file}") from exc
        return record


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_dir(path):
    if path.is_dir():
        return
    ensure_dir(path.parent)
    path.mkdir(exist_ok=True)
    fsync_dir(path.parent)


POLICIES = ("always", "batch", "manual")
# Keep only stores with dirty records alive until an orderly process shutdown.
_pending_stores = set()
_pending_lock = threading.Lock()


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
    if not isinstance(overrides, dict) or any(not isinstance(k, str) or not k
                                              or v not in POLICIES for k, v in overrides.items()):
        raise ValueError("Invalid ANPM checkpoint policy override")
    return dict(overrides)


class RamAdmissions:
    """Committed programs execute from RAM. Full audit reads hydrate receipts from checkpoints."""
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
        self._batch_pending = None
        self._hot = OrderedDict()
        self._dirty = set()
        self._lock = threading.RLock()
        self._retained = 0
        self._aux = None  # Lazily allocated; ordinary Q&A has no additional cache container.
        self._layout_files = {}  # Only records with a physical rewrite codec need a version check.
        self._last_learning = None
        self.checkpoint_errors = {}
        minimum_entry = sys.getsizeof(bytes(32)) + sys.getsizeof(Resident(b"", b"", b"", False))
        with self._read_lock() as exists:
            for file in self.path.glob("*.apm") if exists else ():
                available = self.budget_bytes - self._retained
                if available < minimum_entry:
                    break
                result = self._recover_file(file)
                if result is not None:
                    key, record = result
                    resident = Resident.from_packed(record)
                    if self._weight(key, resident) <= available:
                        self._put(key, resident)

    def _recover_file(self, file):
        try:
            key = bytes.fromhex(file.stem)
            if len(key) != 32:
                raise ValueError(f"Invalid checkpoint filename: {file}")
            record = Packed.read(file, key)
        except (OSError, ValueError) as exc:
            self.checkpoint_errors[file.name] = str(exc)
            return None
        self.checkpoint_errors.pop(file.name, None)
        self._track_component(key, json.loads(record.contract))
        return key, record

    def _track_component(self, key, context):
        if context.get("policy") == "typed-component-v1" and context.get("domain") in ("basic_math", "basic_economics"):
            self._layout_files.setdefault(key, None)

    def _refresh_component(self, key):
        if key not in self._layout_files or key in self._dirty or key not in self._hot:
            return
        path = self._file(key)
        try:
            version = path.stat().st_ctime_ns
        except FileNotFoundError:
            # The established hot-store contract allows an already loaded record to serve.
            return
        if version != self._layout_files[key]:
            with self._read_lock():
                actual = path.stat().st_ctime_ns
                full = Packed.read(path, key)
            prior = self._hot[key]
            if (prior.program, prior.nodes, prior.edges) != (full.program, full.nodes, full.edges):
                self._agree(full._replace(program=prior.program, nodes=prior.nodes, edges=prior.edges), full)
                self._put(key, Resident.from_packed(full))
            self._layout_files[key] = actual

    def policy_for(self, context):
        root = context.get("domain", "")
        operation = root + "." + context.get("operation", "")
        return self.operation_policies.get(operation, self.root_policies.get(root, self.sync_policy))

    def _file(self, key):
        return self.path / (key.hex() + ".apm")

    @staticmethod
    def _weight(key, rec):
        # Empty bytes are interpreter singletons; exclude them throughout.
        return sys.getsizeof(key) + sys.getsizeof(rec) + sum(sys.getsizeof(v) for v in rec if isinstance(v, bytes) and v)

    def _put(self, key, rec):
        old = self._hot.pop(key, None)
        if old is not None:
            self._retained -= self._weight(key, old)
        self._hot[key] = rec
        self._retained += self._weight(key, rec)

    @staticmethod
    def _aux_weight(key, payload):
        # The category is a shared schema label. Each entry owns its tuple, ID and bytes.
        return sys.getsizeof(key) + sys.getsizeof(key[1]) + sys.getsizeof(payload)

    def _discard_aux(self, key):
        payload = self._aux.pop(key)
        self._retained -= self._aux_weight(key, payload)
        if not self._aux:
            self._aux = None

    def read_auxiliary(self, category, identity, loader, *, single_version=False):
        """Load verified bytes on demand under the same entry budget as executable records.

        Durable operands yield RAM first to ordinary pathway records. Changing a
        catalog version can drop its prior keys without decoding the payloads.
        """
        if not isinstance(category, str) or not category or not isinstance(identity, bytes) or len(identity) != 32:
            raise ValueError("Expected an auxiliary category and binary SHA-256 identity")
        key = (category, identity)
        with self._lock:
            if self._retained > self.budget_bytes:
                self._trim()
            if self._aux is not None and key in self._aux:
                self._aux.move_to_end(key)
                return self._aux[key]
            data = loader()
            if not isinstance(data, bytes):
                raise ValueError("Auxiliary loader must return verified immutable bytes")
            if single_version and self._aux is not None:
                for stale in [k for k in self._aux if k[0] == category]:
                    self._discard_aux(stale)
            weight = self._aux_weight(key, data)
            if weight <= self.budget_bytes:
                if self._aux is None:
                    self._aux = OrderedDict()
                self._aux[key] = data
                self._retained += weight
                self._trim()
            return data

    @contextmanager
    def _exclusive(self):
        ensure_dir(self.path)
        written = []
        try:
            with (self.path / ".admit.lock").open("ab") as fd:
                fcntl.flock(fd, fcntl.LOCK_EX)
                self._new_checkpoints = written
                try:
                    yield
                finally:
                    del self._new_checkpoints
        finally:
            for path in written:
                committed(self.path, "Pathway admitted", path)

    @contextmanager
    def _read_lock(self):
        try:
            lock = (self.path / ".admit.lock").open("rb")
        except FileNotFoundError:
            # A reader must not create an empty store. A copied checkpoint directory
            # may lack its transient lock file; create one before accessing records.
            if next(self.path.glob("*.apm"), None) is None:
                yield False
                return
            lock = (self.path / ".admit.lock").open("ab")
        with lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            yield True

    @staticmethod
    def _agree(prior, candidate):
        if (prior.contract, prior.nodes, prior.edges) == (candidate.contract, candidate.nodes, candidate.edges):
            if prior.program == candidate.program:
                return
            from moc_goods_sharing import verify_program
            if not prior.nodes and verify_program(json.loads(prior.contract), json.loads(prior.program),
                                                  json.loads(candidate.program)):
                return
        raise ValueError("A conflicting computation already occupies this contract")

    def _save(self, key, candidate):
        # Under the directory lock, a pre-existing first admission wins.
        target = self._file(key)
        if target.exists():
            prior = Packed.read(target, key)
            self._agree(prior, candidate)
            fsync_dir(self.path)
            return prior
        before_commit(self.path)
        with tempfile.NamedTemporaryFile(dir=self.path, prefix=".writing-", delete=False) as fd:
            tmp = Path(fd.name)
            try:
                fd.write(candidate.serialize())
                fd.flush()
                os.fsync(fd.fileno())
                os.replace(tmp, target)
                try:
                    fsync_dir(self.path)
                except OSError:
                    # The new pathname is still visible after a failed directory sync.
                    # Retract it before releasing the writer lock so a retry really commits.
                    target.unlink()
                    fsync_dir(self.path)
                    raise
            finally:
                tmp.unlink(missing_ok=True)
        self._new_checkpoints.append(target)
        return candidate

    def _flush_keys(self, keys, capture=None):
        captured = None
        if keys:
            with self._exclusive():
                for key in keys:
                    saved = self._save(key, self._hot[key])
                    self._put(key, Resident.from_packed(saved))
                    self._clean(key)
                    if key == capture:
                        captured = saved
        return captured

    def _clean(self, key):
        self._dirty.discard(key)
        if self._batch_pending is not None:
            self._batch_pending.discard(key)
            if not self._batch_pending:
                self._batch_pending = None
        if not self._dirty:
            with _pending_lock:
                _pending_stores.discard(self)

    def flush(self, context=None):
        """Checkpoint pending records, or just the selected admission before a job commits."""
        with self._lock:
            if context is None:
                keys = list(self._dirty)
            else:
                key = hashlib.sha256(encode(context)).digest()
                keys = [key] if key in self._dirty else []
            self._flush_keys(keys)
        if keys and (self.path/"dendrite-training").is_dir():
            from moc_dendrite_handoff import resume
            resume(self)

    def _trim(self, capture=None):
        captured = None
        # Payload cap includes each indexed digest, record tuple and field objects.
        while self._retained > self.budget_bytes:
            if self._aux:
                self._discard_aux(next(iter(self._aux)))
                continue
            key = next(iter(self._hot))
            if key in self._dirty:
                saved = self._flush_keys([key], capture)
                if saved is not None:
                    captured = saved
                continue
            rec = self._hot.pop(key)
            self._retained -= self._weight(key, rec)
        return captured

    def release_checkpointed(self, keys):
        """Retire covered resident copies only after matching their durable executable records."""
        released = 0
        with self._lock, self._read_lock() as available:
            if not available:
                return released
            for key in keys:
                current = self._hot.get(key)
                if current is None or key in self._dirty:
                    continue
                saved = self._recover_file(self._file(key))
                if saved is None:
                    continue
                if current != Resident.from_packed(saved[1]):
                    self.checkpoint_errors[self._file(key).name] = "Durable executable or qualification disagrees with resident pathway"
                    continue
                del self._hot[key]
                self._retained -= self._weight(key, current)
                released += 1
            if not self._hot:
                self._hot.clear()  # Release the now-empty OrderedDict's reserved hash table.
        return released

    def _get(self, key):
        if self._retained > self.budget_bytes:
            self._trim()
        if key in self._hot:
            self._refresh_component(key)
            self._hot.move_to_end(key)
            return self._hot[key]
        # A speculative router key usually has no file. Do not acquire the
        # checkpoint lock or open a receipt on that path. Check again on the
        # next request so publication by a background teacher is visible.
        try:
            self._file(key).stat()
        except FileNotFoundError:
            return None
        with self._read_lock() as exists:
            entry = self._read_checkpoint(key) if exists else None
        if entry is not None:
            self._put(key, Resident.from_packed(entry))
            self._trim()
        return entry

    def _read_checkpoint(self, key):
        target = self._file(key)
        try:
            entry = Packed.read(target, key)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            self.checkpoint_errors[target.name] = str(exc)
            raise
        self.checkpoint_errors.pop(target.name, None)
        self._track_component(key, json.loads(entry.contract))
        return entry

    def _full(self, key, record):
        if not isinstance(record, Resident):
            return record
        full = self._read_checkpoint(key)
        if full is None:
            raise ValueError(f"Missing checkpoint for resident pathway {key.hex()}")
        if (record.program, record.nodes, record.edges) != (full.program, full.nodes, full.edges):
            self._agree(full._replace(program=record.program, nodes=record.nodes, edges=record.edges), full)
            self._put(key, Resident.from_packed(full))
        return full

    def inspect_packed(self, context):
        """Inspect pending bytes or read the validated checkpoint without changing LRU order."""
        key = hashlib.sha256(encode(context)).digest()
        with self._lock:
            rec = self._hot.get(key)
            if rec is not None:
                return self._full(key, rec)
            with self._read_lock() as exists:
                return self._read_checkpoint(key) if exists else None

    def metadata_residency(self, context):
        key = hashlib.sha256(encode(context)).digest()
        with self._lock:
            if key in self._dirty:
                return "pending"
            if key in self._hot:
                return "checkpoint"
            with self._read_lock() as exists:
                return "checkpoint" if exists and self._file(key).is_file() else None

    @staticmethod
    def _digest_key(digest):
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("Invalid contract digest")
        key = bytes.fromhex(digest)
        if len(key) != 32 or key.hex() != digest:
            raise ValueError("Invalid contract digest")
        return key

    def _resident_view(self, key, record):
        """Read only a previously validated immutable checkpoint's contract prefix."""
        file = self._file(key)
        with self._read_lock(), file.open("rb", buffering=0) as stream:
            header = stream.read(HDR.size)
            if len(header) != HDR.size:
                raise ValueError(f"Invalid checkpoint header: {file}")
            magic, contract_length, *others = HDR.unpack(header)
            if (magic not in (MAGIC, OLD_MAGIC) or
                    HDR.size + contract_length + sum(others) + 32 != os.fstat(stream.fileno()).st_size):
                raise ValueError(f"Invalid checkpoint framing: {file}")
            contract = stream.read(contract_length)
        if len(contract) != contract_length or hashlib.sha256(contract).digest() != key:
            raise ValueError(f"Checkpoint contract mismatch: {file}")
        return {**executable_fields(record), "contract": json.loads(contract), "provenance": {}}

    def lookup_id(self, digest, *, include_evidence=True):
        """Resolve a durable endpoint and retrieve its full contract."""
        key = self._digest_key(digest)
        with self._lock:
            rec = self._get(key)
            if isinstance(rec, Resident) and not include_evidence:
                return self._resident_view(key, rec)
            rec = self._full(key, rec)
            return rec.public(include_evidence=include_evidence) if rec is not None else None

    def _execution(self, key):
        with self._lock:
            rec = self._get(key)
            if rec is None:
                return None
            qualified = (rec.numeric_qualified if isinstance(rec, Resident)
                         else numeric_receipt_qualified(evidence_fields(rec.provenance)))
            return {**executable_fields(rec), "numeric_qualified": qualified}

    def lookup_execution(self, context):
        """A resident hit uses the full binary contract digest and reads no receipt or file."""
        return self._execution(hashlib.sha256(encode(context)).digest())

    def lookup_execution_id(self, digest):
        return self._execution(self._digest_key(digest))

    def lookup(self, context):
        encoded = encode(context)
        key = hashlib.sha256(encoded).digest()
        with self._lock:
            rec = self._full(key, self._get(key))
            if rec is None:
                return None
            if rec.contract != encoded:
                raise ValueError("Contract digest collision")
            return {**executable_fields(rec), "provenance": evidence_fields(rec.provenance)}

    def admit(self, context, program, evidence, *, graph=None):
        if not isinstance(context, dict) or not isinstance(evidence, dict):
            raise ValueError("Invalid record fields")
        encoded = encode(context)
        key = hashlib.sha256(encoded).digest()
        nodes, edges = pack_graph(graph, program) if graph is not None else (b"", b"")
        rec = Packed(encoded, b"" if nodes else encode(program), pack_evidence(evidence), nodes, edges)
        with self._lock:
            self._track_component(key, context)
            prior = self._full(key, self._get(key))
            if prior is not None:
                self._agree(prior, rec)
                return evidence_fields(prior.provenance)
            policy = self.policy_for(context)
            if policy == "always":
                with self._exclusive():
                    rec = self._save(key, rec)
                self._put(key, Resident.from_packed(rec))
            else:
                self._put(key, rec)
                self._dirty.add(key)
                with _pending_lock:
                    _pending_stores.add(self)
                if policy == "batch":
                    if self._batch_pending is None:
                        self._batch_pending = set()
                    self._batch_pending.add(key)
            try:
                if policy == "batch" and len(self._batch_pending) >= self.batch_size:
                    rec = self._flush_keys(list(self._batch_pending), key)
                rec = self._trim(key) or rec
            except OSError:
                # A budget- or batch-triggered checkpoint failed. A retry of this
                # admission must be able to retry storage instead of hitting dirty RAM.
                if key in self._dirty:
                    self._clean(key)
                    removed = self._hot.pop(key)
                    self._retained -= self._weight(key, removed)
                raise
            self._last_learning = dt.datetime.now(dt.timezone.utc).isoformat()
            return evidence_fields(rec.provenance)

    def iter_records(self, *, include_evidence=True):
        """Pin a snapshot of committed filenames and local pending records, then stream rows."""
        with self._lock, self._read_lock() as exists:
            for key in self._layout_files:
                self._refresh_component(key)
            hot = dict(self._hot)
            # Holding the shared publication lock here excludes renames that can still roll back.
            # Committed files are immutable. Release the lock before yielding to caller code.
            resident_names = {key.hex() for key in hot}
            remaining = [f for f in self.path.glob("*.apm") if f.stem not in resident_names] if exists else []
        for key, row in hot.items():
            if isinstance(row, Resident):
                if not include_evidence:
                    try:
                        result = self._resident_view(key, row)
                    except (OSError, ValueError) as exc:
                        with self._lock:
                            self.checkpoint_errors[self._file(key).name] = str(exc)
                        continue
                    yield result
                    continue
                with self._lock:
                    recovered = self._recover_file(self._file(key))
                if recovered is None:
                    continue
                row = recovered[1]
            yield row.public(include_evidence=include_evidence)
        for file in remaining:
            with self._lock:
                entry = self._recover_file(file)
            if entry is not None:
                yield entry[1].public(include_evidence=include_evidence)

    def records(self, *, include_evidence=True):
        return sorted(self.iter_records(include_evidence=include_evidence),
                      key=lambda row: hashlib.sha256(encode(row["contract"])).digest())

    def snapshot(self, *, include_evidence=True, scene_disk=False):
        with self._lock, self._read_lock():
            return self.records(include_evidence=include_evidence), self.measure(scene_disk=scene_disk)

    def measure(self, *, scene_disk=False):
        """Owned Python-heap footprint. Excludes transient decoding and shared runtime code."""
        with self._lock:
            for key in self._layout_files:
                self._refresh_component(key)
            fields = {k: 0 for k in Packed._fields}
            fields["contract_ids"] = 0
            if self._layout_files:
                fields["layout_version_index"] = sys.getsizeof(self._layout_files) + sum(
                    sys.getsizeof(value) for value in self._layout_files.values() if value is not None)
            overhead = sum(map(sys.getsizeof, (self._hot, self._dirty, self._lock)))
            if self._batch_pending is not None:
                overhead += sys.getsizeof(self._batch_pending)
            for key, rec in self._hot.items():
                fields["contract_ids"] += sys.getsizeof(key)
                overhead += sys.getsizeof(rec)
                for label, value in zip(rec._fields, rec):
                    if isinstance(value, bytes) and value:
                        fields[label] += sys.getsizeof(value)
            auxiliary_payloads = {}
            if self._aux:
                overhead += sys.getsizeof(self._aux)
                for key, payload in self._aux.items():
                    category = key[0]
                    fields[category] = fields.get(category, 0) + sys.getsizeof(payload)
                    auxiliary_payloads[category] = auxiliary_payloads.get(category, 0) + len(payload)
                    overhead += sys.getsizeof(key) + sys.getsizeof(key[1])
            fields["index_and_bookkeeping"] = overhead
            files = list(self.path.glob("*.apm"))
            rss = None
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) * 1024
                    break
            sizes = [layout(r.nodes, r.edges) for r in self._hot.values() if r.nodes]
            scene_files = {}
            if scene_disk:
                # This is an explicit inventory of immutable SSD files; observing
                # it never brings a graph into RAM or changes the LRU.
                try:
                    with os.scandir(self.path / "scene-pathways-v1") as entries:
                        sizes_on_disk = [e.stat().st_size for e in entries
                                         if re.fullmatch(r"[0-9a-f]{64}\.bin", e.name)]
                except FileNotFoundError:
                    sizes_on_disk = []
                scene_files = {"scene_checkpoint_files": len(sizes_on_disk),
                               "scene_checkpoint_bytes": sum(sizes_on_disk)}
            return {
                **scene_files,
                "schema": "anpm.pathway-memory.v1",
                "checkpoint_errors": dict(self.checkpoint_errors),
                "measured_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "last_learning_at_utc": self._last_learning,
                "resident_bytes": sum(fields.values()), "breakdown": fields,
                "contract_id_payload_bytes": 32 * len(self._hot),
                "entry_budget_used_bytes": self._retained,
                "auxiliary_payload_bytes": auxiliary_payloads,
                "resident_records": len(self._hot), "checkpoint_records": len(files),
                "checkpoint_bytes": sum(file.stat().st_size for file in files),
                "pending_records": len(self._dirty), "budget_bytes": self.budget_bytes,
                "process_rss_bytes": rss, "sync_policy": self.sync_policy, "batch_size": self.batch_size,
                "root_policies": dict(self.root_policies), "operation_policies": dict(self.operation_policies),
                "shared_opcode_table_bytes": shared_table_bytes(),
                "graph_opcode_bytes": sum(n for _, n, _ in sizes),
                "graph_header_bytes": sum(1+width for width, _, _ in sizes),
                "graph_operand_bytes": sum(width*e for width, _, e in sizes),
                "graph_nodes": sum(n for _, n, _ in sizes),
                "graph_edges": sum(e for _, _, e in sizes),
            }
