"""Scoped teaching evidence (backed by C++20 libanpm_portable.so teaching_claims)."""
import ctypes as C
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import tempfile
import zlib

from moc_native_portable import (
    lib,
    raise_claims,
    take_claims_json,
    take_claims_string,
    to_json_bytes,
)
from moc_ram import encode, fsync_dir

MAGIC = b"ATC1"
HEADER = struct.Struct("<4sBII")
ENTRY = struct.Struct("<32sB32s")
CRC = struct.Struct("<I")
LOCAL, ACCEPTED, REJECTED = 1, 2, 3
BROAD, DISPUTED = 1, 2


def _store_root(store):
    return Path(getattr(store, "path", store)).expanduser().resolve()


def _id(value):
    out = C.c_void_p()
    if lib().anpm_claims_witness_id(to_json_bytes(value), C.byref(out)) != 1:
        raise_claims(ValueError)
    return take_claims_string(out)


def directory(store):
    return _store_root(store) / "teaching-v1"


def _where(store, domain, relation):
    if not isinstance(domain, str) or not isinstance(relation, str):
        raise ValueError("Invalid teaching domain or relation")
    cid_out = C.c_void_p()
    dir_out = C.c_void_p()
    if lib().anpm_claims_where(
        os.fsencode(_store_root(store)),
        domain.encode("utf-8"),
        relation.encode("utf-8"),
        C.byref(cid_out),
        C.byref(dir_out),
    ) != 1:
        raise_claims(ValueError)
    cid = take_claims_string(cid_out)
    folder = Path(take_claims_string(dir_out))
    return cid, folder


def _source(source_id):
    if not isinstance(source_id, str):
        raise ValueError("Invalid teaching source")
    buf = (C.c_char * 32)()
    if lib().anpm_claims_source_hash(source_id.encode("utf-8"), buf) != 1:
        raise_claims(ValueError)
    return bytes(buf)


def claim_status(store, domain, relation, source_id):
    if not isinstance(domain, str) or not isinstance(relation, str) or not isinstance(source_id, str):
        raise ValueError("Invalid teaching claim arguments")
    out = C.c_void_p()
    if lib().anpm_claims_status(
        os.fsencode(_store_root(store)),
        domain.encode("utf-8"),
        relation.encode("utf-8"),
        source_id.encode("utf-8"),
        C.byref(out),
    ) != 1:
        raise_claims(ValueError)
    return take_claims_json(out)


def freeze_challenge(store, domain, relation, source_id, prediction):
    if not isinstance(domain, str) or not isinstance(relation, str) or not isinstance(source_id, str):
        raise ValueError("Invalid teaching challenge arguments")
    out = C.c_void_p()
    if lib().anpm_claims_freeze_challenge(
        os.fsencode(_store_root(store)),
        domain.encode("utf-8"),
        relation.encode("utf-8"),
        source_id.encode("utf-8"),
        to_json_bytes(prediction),
        C.byref(out),
    ) != 1:
        raise_claims(ValueError)
    return take_claims_string(out)


def record_trial(store, domain, relation, source_id, teacher_id, checks, *, challenge=None, evidence=None):
    payload = {
        "domain": domain,
        "relation": relation,
        "source_id": source_id,
        "teacher_id": teacher_id,
        "checks": checks,
        "challenge": challenge,
        "evidence": evidence,
    }
    try:
        raw = to_json_bytes(payload)
    except (TypeError, ValueError):
        raise ValueError("Invalid teaching trial payload") from None
    out = C.c_void_p()
    if lib().anpm_claims_record_trial(os.fsencode(_store_root(store)), raw, C.byref(out)) != 1:
        raise_claims(ValueError)
    status = take_claims_json(out)
    if status.get("active"):
        from moc_learning_events import committed

        committed(store, "claim:" + str(domain), _where(store, domain, relation)[1] / "index.bin")
    return status


def _publish(path, payload):
    path = Path(path)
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


def recent_claims(store, limit=8):
    out = C.c_void_p()
    if lib().anpm_claims_recent(os.fsencode(_store_root(store)), int(limit), C.byref(out)) != 1:
        raise_claims(ValueError)
    return take_claims_json(out)


def enqueue_topic(store, subject, facet, *, root_id, teacher_id):
    from moc_teaching_agenda import enqueue

    return enqueue(store, subject, facet, root_id=root_id, teacher_id=teacher_id)
