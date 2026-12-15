"""Thin Python FFI bridge to C++20 libanpm_store.so ACL1/AES1 context links."""
import ctypes as C
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import struct

from moc_learning_events import before_commit, committed
from moc_native_store import COMMIT_HOOK, lib, raise_native, take_bytes, take_json, to_json_bytes

HEADER = struct.Struct("<4s32s32sBBB")
CHECK = struct.Struct("<I")
AUTO_PREFIX = "expr.v1."
ACTIVE_NAME = "active-expressions.bin"


def contract_id(contract):
    buf = C.create_string_buffer(65)
    if lib().anpm_contract_id(to_json_bytes(contract), buf) < 0:
        raise_native()
    return buf.value.decode("ascii")


@dataclass(frozen=True)
class Link:
    parent: str
    target: str
    role: str
    input_type: str
    output_type: str

    def pack(self):
        out_p, out_n = C.c_void_p(), C.c_size_t()
        if lib().anpm_link_pack(
            self.parent.encode("ascii"),
            self.target.encode("ascii"),
            self.role.encode("utf-8"),
            self.input_type.encode("utf-8"),
            self.output_type.encode("utf-8"),
            C.byref(out_p),
            C.byref(out_n),
        ) < 0:
            raise_native()
        return take_bytes(out_p, out_n)

    @classmethod
    def unpack(cls, data):
        raw = bytes(data)
        out = C.c_void_p()
        if lib().anpm_link_unpack(raw, len(raw), C.byref(out)) < 0:
            raise_native()
        d = take_json(out)
        return cls(d["parent"], d["target"], d["role"], d["input_type"], d["output_type"])


def reference(parent_contract, role, target_contract, input_type, output_type):
    return Link(contract_id(parent_contract), contract_id(target_contract), role, input_type, output_type)


def _file(store_path, payload):
    return Path(store_path) / "context-links" / (sha256(payload).hexdigest() + ".acl")


@COMMIT_HOOK
def _ON_BEFORE(_ctx, store_b, _reason, _path):
    before_commit(Path(os.fsdecode(store_b)))


@COMMIT_HOOK
def _ON_AFTER(_ctx, store_b, reason_b, path_b):
    committed(Path(os.fsdecode(store_b)), reason_b.decode("utf-8"), Path(os.fsdecode(path_b)))


def remember(store_path, parent_contract, role, target_contract, input_type, output_type):
    out = C.c_void_p()
    if lib().anpm_link_remember(
        os.fsencode(store_path),
        to_json_bytes(parent_contract),
        role.encode("utf-8"),
        to_json_bytes(target_contract),
        input_type.encode("utf-8"),
        output_type.encode("utf-8"),
        _ON_BEFORE,
        _ON_AFTER,
        None,
        C.byref(out),
    ) < 0:
        raise_native()
    d = take_json(out)
    return Link(d["parent"], d["target"], d["role"], d["input_type"], d["output_type"])


def active_set(store_path):
    out = C.c_void_p()
    if lib().anpm_link_active_set(os.fsencode(store_path), C.byref(out)) < 0:
        raise_native()
    return frozenset(take_json(out))


def publish_active(store_path, links):
    payload = [
        {"parent": l.parent, "target": l.target, "role": l.role,
         "input_type": l.input_type, "output_type": l.output_type}
        for l in links
    ]
    out = C.c_void_p()
    if lib().anpm_link_publish_active(
        os.fsencode(store_path), to_json_bytes(payload), _ON_BEFORE, _ON_AFTER, None, C.byref(out)
    ) < 0:
        raise_native()
    return take_json(out)


def resolve(store_path, parent_contract, role, target_contract, input_type, output_type):
    try:
        return lib().anpm_link_resolve(
            os.fsencode(store_path),
            to_json_bytes(parent_contract),
            role.encode("utf-8"),
            to_json_bytes(target_contract),
            input_type.encode("utf-8"),
            output_type.encode("utf-8"),
        ) == 1
    except (OSError, ValueError):
        return False


def inventory(store_path):
    out = C.c_void_p()
    if lib().anpm_link_inventory(os.fsencode(store_path), C.byref(out)) < 0:
        raise_native()
    data = take_json(out)
    links = [Link(d["parent"], d["target"], d["role"], d["input_type"], d["output_type"]) for d in data["links"]]
    return links, data["errors"]


def matching_targets(store_path, parent_contract, role, input_type, output_type):
    out = C.c_void_p()
    if lib().anpm_link_matching_targets(
        os.fsencode(store_path),
        to_json_bytes(parent_contract),
        role.encode("utf-8"),
        input_type.encode("utf-8"),
        output_type.encode("utf-8"),
        C.byref(out),
    ) < 0:
        raise_native()
    return tuple(take_json(out))
