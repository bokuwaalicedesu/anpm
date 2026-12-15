"""Scoped teaching evidence. The serving index holds only hashes, flags and counts.

A source is the origin of the evidence (e.g. a compiled scene or a topic
lesson). A challenge commits to a prediction on a different source before its
verifier runs. The caller owns the domain-specific target and control checks.
"""
from bisect import bisect_left
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
import struct
import tempfile
import zlib

from moc_ram import encode, fsync_dir
from moc_router_cycle import _lock, _read, _save

MAGIC = b"ATC1"
HEADER = struct.Struct("<4sBII")
ENTRY = struct.Struct("<32sB32s")
CRC = struct.Struct("<I")
LOCAL, ACCEPTED, REJECTED = 1, 2, 3
BROAD, DISPUTED = 1, 2


def _id(value):
    return sha256(encode(value)).hexdigest()


def _text(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ValueError(f"Invalid teaching {name}")
    return value


def directory(store):
    return Path(getattr(store, "path", store)).expanduser().resolve() / "teaching-v1"


def _where(store, domain, relation):
    key = _id([_text(domain, "domain"), _text(relation, "relation")])
    return key, directory(store) / "claims" / key


def _source(source_id):
    return bytes.fromhex(_id(_text(source_id, "source")))


def _read_index(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return 0, 0, 0, b""
    return _index(path, info.st_ino, info.st_size, info.st_mtime_ns)


@lru_cache(maxsize=256)
def _index(path, inode, size, mtime):
    payload = path.read_bytes()
    if len(payload) < HEADER.size + CRC.size:
        raise ValueError("Incomplete teaching index")
    magic, flags, count, known = HEADER.unpack_from(payload)
    if (magic != MAGIC or flags > DISPUTED or known > count or
            len(payload) != HEADER.size + count * ENTRY.size + CRC.size or
            zlib.crc32(payload[:-CRC.size]) != CRC.unpack_from(payload, len(payload)-CRC.size)[0]):
        raise ValueError("Invalid teaching index")
    return flags, count, known, payload[HEADER.size:-CRC.size]


def _row(data, count, source):
    pos = bisect_left(range(count), source, key=lambda i: data[i*ENTRY.size:i*ENTRY.size+32])
    entry = data[pos*ENTRY.size:(pos+1)*ENTRY.size]
    return pos, ENTRY.unpack(entry) if entry and entry[:32] == source else None


def _status(key, flags, known, row):
    active = bool(row and row[1] in (LOCAL, ACCEPTED))
    global_scope = {0:"local" if known else "withheld", BROAD:"promoted", DISPUTED:"quarantined"}[flags]
    scope = global_scope if active and flags == BROAD else "local" if active else (
        "quarantined" if flags == DISPUTED else "withheld")
    return {"claim_id":key, "scope":scope, "active":active, "local_count":known,
            "generalization":global_scope, "evidence_id":row[2].hex() if row else None}


def claim_status(store, domain, relation, source_id):
    key, folder = _where(store, domain, relation)
    flags, count, known, data = _read_index(folder/"index.bin")
    _, row = _row(data, count, _source(source_id))
    return _status(key, flags, known, row)


def freeze_challenge(store, *, domain, relation, source_id, prediction):
    key, folder = _where(store, domain, relation)
    source = _source(source_id)
    if not isinstance(prediction, dict) or not prediction:
        raise ValueError("A transfer challenge requires a concrete prediction")
    challenge_id = _id([key, source_id, prediction])
    path = folder / ("challenge-"+source.hex()+".json")
    with _lock(folder/"lock"):
        if path.is_file():
            if _read(path)["challenge_id"] != challenge_id:
                raise ValueError("A different prediction was already frozen for this source")
            return challenge_id
        flags, count, known, data = _read_index(folder/"index.bin")
        _, existing = _row(data, count, source)
        if not known or existing:
            raise ValueError("Freeze a prediction after a local lesson and before grading a different source")
        _save(path, {"claim_id":key, "challenge_id":challenge_id, "source_id":source_id,
                     "prediction":prediction, "prior_index_sha256":sha256(data).hexdigest()})
    return challenge_id


def _publish(path, payload):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".index-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(payload)
            stream.write(CRC.pack(zlib.crc32(payload)))
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            fsync_dir(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def record_trial(store, *, domain, relation, source_id, teacher_id, checks, challenge=None, evidence=None):
    key, folder = _where(store, domain, relation)
    source = _source(source_id)
    _text(teacher_id, "teacher request ID")
    if not isinstance(checks, dict) or not {"target","control"} <= checks.keys() or any(
            type(result) is not bool for result in checks.values()):
        raise ValueError("Independent target and control results are required")
    evidence = {} if evidence is None else evidence
    if not isinstance(evidence, dict):
        raise ValueError("Invalid teaching evidence")
    receipt = dict(domain=domain, relation=relation, source_id=source_id, teacher_id=teacher_id,
                   checks=checks, challenge=challenge, evidence=evidence)
    witness = _id(receipt)
    with _lock(folder/"lock"):
        flags, count, known, data = _read_index(folder/"index.bin")
        pos, old = _row(data, count, source)
        if old and old[2].hex() == witness:
            return _status(key, flags, known, old)
        if challenge:
            freeze = folder/("challenge-"+source.hex()+".json")
            frozen = _read(freeze) if freeze.is_file() else {}
            if (frozen.get("challenge_id") != challenge or
                    frozen.get("prediction") != evidence.get("prediction") or old):
                raise ValueError("This result has no matching ungraded prediction for this source")
        passed = all(checks.values())
        outcome = ACCEPTED if passed and challenge else LOCAL if passed else REJECTED
        if challenge:
            flags = BROAD if passed and flags != DISPUTED else DISPUTED
        elif old and not passed and flags == BROAD:
            flags = DISPUTED
        # Keep the full verifier evidence on disk. A published index always
        # references an already durable receipt. Repeating an interrupted
        # write simply completes publication of the same observation.
        record_file = folder/(witness+".json")
        if not record_file.exists():
            _save(record_file, receipt)
        row = (source, outcome, bytes.fromhex(witness))
        other_end = pos+int(old is not None)
        data = data[:pos*ENTRY.size]+ENTRY.pack(*row)+data[other_end*ENTRY.size:]
        known += int(passed) - int(bool(old and old[1] in (ACCEPTED, LOCAL)))
        _publish(folder/"index.bin", HEADER.pack(MAGIC, flags, count+int(old is None), known)+data)
        status = _status(key, flags, known, row)
    from moc_learning_events import committed
    committed(store, "Teaching relationship changed", folder/"index.bin")
    return status


def recent_claims(store, limit=8):
    """Read display summaries on demand. Evidence text stays off the hot path."""
    paths = (directory(store)/"claims").glob("*/index.bin")
    rows = []
    for path in sorted(paths, key=lambda p:p.stat().st_mtime_ns, reverse=True)[:limit]:
        flags, count, known, data = _read_index(path)
        if count:
            _, _, witness = ENTRY.unpack_from(data)
            entry = _read(path.parent/(witness.hex()+".json"))
            rows.append(dict(domain=entry["domain"], relation=entry["relation"], sources=count,
                             active=known, scope=_status("",flags,known,None)["generalization"]))
    return rows


def enqueue_topic(store, subject, facet, *, root_id, teacher_id):
    from moc_teaching_agenda import enqueue
    return enqueue(store, subject, facet, root_id=root_id, teacher_id=teacher_id)
