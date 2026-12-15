"""Packed, RAM-first admission records with atomic per-contract checkpoints on Linux."""
import datetime as dt
import fcntl
import hashlib
import json
import os
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
import struct
import sys
import tempfile
import threading
from typing import NamedTuple


SCHEMA = "anpm.expression-dag.v1"
OPS = ("base", "rate", "1", "100", "add", "subtract", "multiply", "divide")
HDR = struct.Struct("<8s5I")
WORD = struct.Struct("<I")
PAIR = struct.Struct("<II")
MAGIC = b"ANPMram1"


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")


def pack_graph(graph, program):
    nodes = graph["nodes"]
    output = graph["output"]
    if (graph.get("schema") != SCHEMA or not isinstance(nodes, list) or not nodes
            or type(output) is not int or not 0 <= output < len(nodes)
            or program != [node["op"] for node in nodes]):
        raise ValueError("Invalid expression graph or program")
    codes, wires = bytearray(WORD.pack(output)), bytearray()
    for pos, node in enumerate(nodes):
        op = node["op"]
        literal = op == "constant"
        name = node["value"] if literal else op
        if name not in OPS or literal != (name in ("1", "100")):
            raise ValueError("Unsupported node operation")
        code = OPS.index(name)
        inputs = node["inputs"]
        if (not isinstance(inputs, list) or len(inputs) != (2 if code >= 4 else 0)
                or any(type(x) is not int or not 0 <= x < pos for x in inputs)):
            raise ValueError("Invalid operand references")
        codes.append(code)
        if inputs:
            wires.extend(PAIR.pack(*inputs))
    return bytes(codes), bytes(wires)


def unpack_graph(codes, wires):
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
    return {"schema": SCHEMA, "output": output, "nodes": nodes}


class Packed(NamedTuple):
    contract: bytes
    program: bytes
    provenance: bytes
    nodes: bytes
    edges: bytes

    def public(self):
        value = {"contract": json.loads(self.contract), "provenance": json.loads(self.provenance)}
        if self.nodes:
            graph = unpack_graph(self.nodes, self.edges)
            value.update(graph=graph, program=[node["op"] for node in graph["nodes"]])
        else:
            value["program"] = json.loads(self.program)
        return value

    def serialize(self):
        body = HDR.pack(MAGIC, *(len(v) for v in self)) + b"".join(self)
        return body + hashlib.sha256(body).digest()

    @classmethod
    def read(cls, file, key):
        raw = file.read_bytes()
        if len(raw) < HDR.size + 32 or hashlib.sha256(raw[:-32]).digest() != raw[-32:]:
            raise ValueError(f"Invalid checkpoint checksum: {file}")
        magic, *lengths = HDR.unpack_from(raw)
        if magic != MAGIC or sum(lengths) + HDR.size + 32 != len(raw):
            raise ValueError(f"Invalid checkpoint header: {file}")
        pos, parts = HDR.size, []
        for n in lengths:
            parts.append(raw[pos:pos+n])
            pos += n
        record = cls(*parts)
        if hashlib.sha256(record.contract).digest() != key:
            raise ValueError(f"Checkpoint contract mismatch: {file}")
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


class RamAdmissions:
    """Resident records are immutable. Queries only touch disk on misses or evictions."""
    def __init__(self, directory, *, budget_bytes=64 * 1024 * 1024, sync_policy="always", batch_size=16):
        if sync_policy not in ("always", "batch", "manual") or budget_bytes < 0 or batch_size < 1:
            raise ValueError("Invalid ANPM memory budget, checkpoint policy or batch size")
        self.path = Path(directory).expanduser().resolve()
        self.sync_policy = sync_policy
        self.budget_bytes = budget_bytes
        self.batch_size = batch_size
        self._hot = OrderedDict()
        self._dirty = set()
        self._lock = threading.RLock()
        self._retained = 0
        self._last_learning = None
        for file in sorted(self.path.glob("*.apm")):
            key = bytes.fromhex(file.stem)
            self._put(key, Packed.read(file, key))
            self._trim()

    def _file(self, key):
        return self.path / (key.hex() + ".apm")

    @staticmethod
    def _weight(key, rec):
        # Empty bytes are interpreter singletons; exclude them throughout.
        return sys.getsizeof(key) + sys.getsizeof(rec) + sum(sys.getsizeof(v) for v in rec if v)

    def _put(self, key, rec):
        old = self._hot.pop(key, None)
        if old is not None:
            self._retained -= self._weight(key, old)
        self._hot[key] = rec
        self._retained += self._weight(key, rec)

    @contextmanager
    def _exclusive(self):
        ensure_dir(self.path)
        with (self.path / ".admit.lock").open("ab") as fd:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield

    @staticmethod
    def _agree(prior, candidate):
        if (prior.contract != candidate.contract or prior.program != candidate.program
                or prior.nodes != candidate.nodes or prior.edges != candidate.edges):
            raise ValueError("A conflicting computation already occupies this contract")

    def _save(self, key, candidate):
        # Under the directory lock, a pre-existing first admission wins.
        target = self._file(key)
        if target.exists():
            prior = Packed.read(target, key)
            self._agree(prior, candidate)
            fsync_dir(self.path)
            return prior
        with tempfile.NamedTemporaryFile(dir=self.path, prefix=".writing-", delete=False) as fd:
            tmp = Path(fd.name)
            try:
                fd.write(candidate.serialize())
                fd.flush()
                os.fsync(fd.fileno())
                os.replace(tmp, target)
                fsync_dir(self.path)
            finally:
                tmp.unlink(missing_ok=True)
        return candidate

    def _flush_keys(self, keys):
        if keys:
            with self._exclusive():
                for key in keys:
                    saved = self._save(key, self._hot[key])
                    self._put(key, saved)
                    self._dirty.discard(key)

    def flush(self):
        with self._lock:
            self._flush_keys(list(self._dirty))

    def _trim(self):
        # Payload cap includes each indexed digest, record tuple and field objects.
        while self._hot and self._retained > self.budget_bytes:
            key = next(iter(self._hot))
            if key in self._dirty:
                self._flush_keys([key])
            rec = self._hot.pop(key)
            self._retained -= self._weight(key, rec)

    def _get(self, key):
        if key in self._hot:
            self._hot.move_to_end(key)
            return self._hot[key]
        try:
            entry = Packed.read(self._file(key), key)
        except FileNotFoundError:
            return None
        self._put(key, entry)
        self._trim()
        return entry

    def lookup(self, context):
        encoded = encode(context)
        key = hashlib.sha256(encoded).digest()
        with self._lock:
            rec = self._get(key)
            if rec is None:
                return None
            if rec.contract != encoded:
                raise ValueError("Contract digest collision")
            row = rec.public()
            del row["contract"]
            return row

    def admit(self, context, program, evidence, *, graph=None):
        encoded = encode(context)
        key = hashlib.sha256(encoded).digest()
        nodes, edges = pack_graph(graph, program) if graph is not None else (b"", b"")
        rec = Packed(encoded, b"" if nodes else encode(program), encode(evidence), nodes, edges)
        with self._lock:
            prior = self._get(key)
            if prior is not None:
                self._agree(prior, rec)
                return json.loads(prior.provenance)
            if self.sync_policy == "always":
                with self._exclusive():
                    rec = self._save(key, rec)
            self._put(key, rec)
            if self.sync_policy != "always":
                self._dirty.add(key)
                if self.sync_policy == "batch" and len(self._dirty) >= self.batch_size:
                    self.flush()
                    rec = self._hot[key]
            self._trim()
            self._last_learning = dt.datetime.now(dt.timezone.utc).isoformat()
            return json.loads(rec.provenance)

    def records(self):
        with self._lock:
            rows = dict(self._hot)
            for file in self.path.glob("*.apm"):
                key = bytes.fromhex(file.stem)
                if key not in rows:
                    rows[key] = Packed.read(file, key)
            return [row.public() for _, row in sorted(rows.items())]

    def snapshot(self):
        with self._lock:
            return self.records(), self.measure()

    def measure(self):
        """Owned Python-heap footprint. Excludes transient decoding and shared runtime code."""
        with self._lock:
            fields = {k: 0 for k in Packed._fields}
            overhead = sum(map(sys.getsizeof, (self._hot, self._dirty, self._lock)))
            for key, rec in self._hot.items():
                overhead += sys.getsizeof(key) + sys.getsizeof(rec)
                for label, value in zip(fields, rec):
                    if value:
                        fields[label] += sys.getsizeof(value)
            fields["index_and_bookkeeping"] = overhead
            files = list(self.path.glob("*.apm"))
            rss = None
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) * 1024
                    break
            return {
                "schema": "anpm.pathway-memory.v1",
                "measured_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "last_learning_at_utc": self._last_learning,
                "resident_bytes": sum(fields.values()), "breakdown": fields,
                "resident_records": len(self._hot), "checkpoint_records": len(files),
                "checkpoint_bytes": sum(file.stat().st_size for file in files),
                "pending_records": len(self._dirty), "budget_bytes": self.budget_bytes,
                "process_rss_bytes": rss, "sync_policy": self.sync_policy, "batch_size": self.batch_size,
                "graph_nodes": sum(len(r.nodes)-WORD.size for r in self._hot.values() if r.nodes),
                "graph_edges": sum(len(r.edges)//WORD.size for r in self._hot.values()),
            }
