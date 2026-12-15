"""Typed integer expression and positional CLI components (backed by C++20 libanpm_store.so)."""
import ctypes as C
from functools import lru_cache
import subprocess
import sys
from typing import NamedTuple

from moc_native_store import lib as _store_lib, raise_native, take_bytes, take_json, to_json_bytes

# Prefix-coded integer syntax. Constants are unsigned 16-bit; input references are bytes.
ARG0, ARG1, CONST, ADD, SUB, MUL, DIV = range(7)
SIGNS = {ADD: "+", SUB: "-", MUL: "*", DIV: "//"}
ACTIONS = ("ARGS", "ARITY", "PARSE", "NATURAL", "APPLY", "LABEL")
PORTS = {
    "math": (("price", "quantity"), ("subtotal",)),
    "economics": (("subtotal", "rate"), ("tax", "total")),
}
REF_BASE = 8
MAX_CODE = 250


class Use(NamedTuple):
    offset: int
    producer: int

    @property
    def shared(self):
        return self.offset != self.producer


class Instruction(NamedTuple):
    offset: int
    opcode: int
    value: int | None
    operands: tuple


class IntegerProgram(NamedTuple):
    terms: tuple
    outputs: tuple
    operations: int
    references: int


def order_for_ports(requested, bound, interfaces):
    """Find one producer per required role and emit dependencies before each consumer (C++)."""
    out = C.c_void_p()
    req_json = to_json_bytes(list(requested))
    bound_json = to_json_bytes(sorted(bound))
    iface_json = to_json_bytes({k: [list(v[0]), list(v[1])] for k, v in interfaces.items()})
    if _store_lib().anpm_goods_order_for_ports(req_json, bound_json, iface_json, C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)


def compile_function(kind, answer):
    """Compile a bounded two-argument integer function via C++."""
    if not isinstance(kind, str) or not isinstance(answer, str):
        raise ValueError("Invalid goods function arguments")
    out = C.c_void_p()
    out_len = C.c_size_t()
    if _store_lib().anpm_goods_compile_function(
        kind.encode("utf-8"), answer.encode("utf-8"), C.byref(out), C.byref(out_len)
    ) != 1:
        raise_native(ValueError)
    return take_bytes(out, out_len)


@lru_cache(maxsize=128)
def decode_integer(blob, output_count):
    """Postorder definitions, ordered operand uses and output uses (C++)."""
    if not isinstance(blob, bytes) or not 0 < len(blob) <= MAX_CODE or not 1 <= output_count <= MAX_CODE:
        raise ValueError("Invalid integer program size")
    out = C.c_void_p()
    if _store_lib().anpm_goods_decode_integer(blob, len(blob), int(output_count), C.byref(out)) != 1:
        raise_native(ValueError)
    data = take_json(out)
    terms = tuple(
        Instruction(
            t["offset"],
            t["opcode"],
            t["value"],
            tuple(Use(u["offset"], u["producer"]) for u in t["operands"]),
        )
        for t in data["terms"]
    )
    outputs = tuple(Use(u["offset"], u["producer"]) for u in data["outputs"])
    return IntegerProgram(terms, outputs, data["operations"], data["references"])


def expressions(blob, args, outputs):
    """Evaluate each stored operation once, or print its expanded formula (C++)."""
    if not isinstance(blob, bytes):
        raise ValueError("Invalid integer program size")
    out = C.c_void_p()
    symbolic = isinstance(args[0], str)
    if symbolic:
        rc = _store_lib().anpm_goods_eval_symbolic(
            blob, len(blob), args[0].encode("utf-8"), args[1].encode("utf-8"), int(outputs), C.byref(out)
        )
    else:
        rc = _store_lib().anpm_goods_eval_integer(
            blob, len(blob), int(args[0]), int(args[1]), int(outputs), C.byref(out)
        )
    if rc != 1:
        raise_native(ValueError)
    vals = take_json(out)
    return tuple(vals) if symbolic else tuple(int(v) for v in vals)


@lru_cache(maxsize=128)
def source_assignments(blob, args, output_names):
    """Lower explicit references to real Python locals (C++)."""
    if not isinstance(blob, bytes):
        raise ValueError("Invalid integer program size")
    out = C.c_void_p()
    rc = _store_lib().anpm_goods_source_assignments(
        blob,
        len(blob),
        args[0].encode("utf-8"),
        args[1].encode("utf-8"),
        to_json_bytes(list(output_names)),
        C.byref(out),
    )
    if rc != 1:
        raise_native(ValueError)
    return tuple((row[0], row[1]) for row in take_json(out))


def check_math(kind, blob):
    """Independent exact half-up integer oracle (C++)."""
    if not isinstance(kind, str) or not isinstance(blob, bytes):
        raise ValueError("Invalid goods math check input")
    out = C.c_void_p()
    if _store_lib().anpm_goods_check_math(kind.encode("utf-8"), blob, len(blob), C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)


def extract_actions(answer):
    """Lower a teacher's ordered prose procedure (C++)."""
    if not isinstance(answer, str):
        raise ValueError("No numbered procedure")
    out = C.c_void_p()
    out_len = C.c_size_t()
    if _store_lib().anpm_goods_extract_actions(answer.encode("utf-8"), C.byref(out), C.byref(out_len)) != 1:
        raise_native(ValueError)
    return take_bytes(out, out_len)


def compile_actions(answer):
    """Compile space-separated CLI action names (C++)."""
    if not isinstance(answer, str):
        raise ValueError("Incomplete positional CLI instruction sequence")
    out = C.c_void_p()
    out_len = C.c_size_t()
    if _store_lib().anpm_goods_compile_actions(answer.encode("utf-8"), C.byref(out), C.byref(out_len)) != 1:
        raise_native(ValueError)
    return take_bytes(out, out_len)


def action_names(blob):
    """Decode CLI action opcode sequence (C++)."""
    if not isinstance(blob, (bytes, bytearray)):
        raise ValueError("Invalid CLI instructions")
    raw = bytes(blob)
    out = C.c_void_p()
    if _store_lib().anpm_goods_action_names(raw, len(raw), C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)


def cli_lines(actions):
    """Emit positional CLI Python lines for action opcodes (C++)."""
    if not isinstance(actions, (bytes, bytearray)):
        raise ValueError("Invalid CLI instructions")
    raw = bytes(actions)
    out = C.c_void_p()
    if _store_lib().anpm_goods_cli_lines(raw, len(raw), C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)


def check_actions(blob):
    """Static effects plus native C++ geometry-kernel verification via libanpm_portable.so."""
    if not isinstance(blob, (bytes, bytearray)):
        raise ValueError("Invalid CLI instructions")
    from moc_native_portable import lib as _portable_lib, raise_portable, take_json as _take_json

    raw = bytes(blob)
    out = C.c_void_p()
    if _portable_lib().anpm_portable_check(b"receipt_cli", raw, len(raw), C.byref(out)) != 1:
        raise_portable(ValueError)
    return _take_json(out)
