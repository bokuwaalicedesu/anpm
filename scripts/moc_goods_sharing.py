"""Thin Python FFI bridge to C++20 libanpm_store.so integer common-subexpression rewrites."""
import ctypes as C

from moc_goods_ir import CONST, REF_BASE, SIGNS
from moc_native_store import lib, raise_native, take_json, to_json_bytes


def _signatures(graph, intern):
    keys = {}
    for term in graph.terms:
        identity = term.opcode, term.value, tuple(keys[u.producer] for u in term.operands)
        keys[term.offset] = intern.setdefault(identity, len(intern))
    return keys


def _serialize(graph, terms, keys, selected, limit):
    payload = bytearray()
    locations = {}
    first_location = {}

    def emit(use):
        target = use.producer
        key = keys[target]
        if use.shared or key in selected and key in first_location:
            producer = locations.get(target, first_location[key])
            payload.append(REF_BASE + producer)
            return
        term = terms[target]
        start = len(payload)
        payload.append(term.opcode)
        if term.opcode == CONST:
            payload.extend(term.value.to_bytes(2, "big"))
        for operand in term.operands:
            emit(operand)
        if term.opcode in SIGNS:
            locations[target] = start
            first_location.setdefault(key, start)

    for output in graph.outputs:
        emit(output)
    if len(payload) > limit:
        raise ValueError("Sharing increased the physical program size")
    return bytes(payload)


def verify_program(contract, before, after):
    try:
        rc = lib().anpm_goods_verify_program(
            to_json_bytes(contract), to_json_bytes(before), to_json_bytes(after)
        )
        return rc == 1
    except (TypeError, ValueError):
        return False


def iter_candidates(contract, program):
    out = C.c_void_p()
    if lib().anpm_goods_iter_candidates(to_json_bytes(contract), to_json_bytes(program), C.byref(out)) < 0:
        raise_native()
    for label, rewritten in take_json(out):
        yield label, rewritten


def rewrite_program(contract, program):
    return next((p for _, p in iter_candidates(contract, program)), None)


def describe_program(contract, program):
    out = C.c_void_p()
    rc = lib().anpm_goods_describe_program(to_json_bytes(contract), to_json_bytes(program), C.byref(out))
    if rc < 0:
        raise_native()
    if rc == 0:
        lib().anpm_store_free(out)
        return None
    return take_json(out)
