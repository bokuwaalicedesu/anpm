"""Thin Python FFI bridge to C++20 libanpm_store.so graph codec."""
import ctypes as C
from functools import lru_cache
import sys

from moc_native_store import lib, raise_native, take_bytes, take_json, to_json_bytes

EXPRESSION = "anpm.expression-dag.v1"
GROUNDED = "anpm.grounded-dag.v1"
CLARIFICATION = "anpm.clarification-dag.v1"
DIALECT = {EXPRESSION: 0, GROUNDED: 128, CLARIFICATION: 64}
SCHEMAS = {tag: schema for schema, tag in DIALECT.items()}
NAMES = ("base", "rate", "1", "100", "add", "subtract", "multiply", "divide", "parameter",
         "whole", "per_unit", "share")
EXPR_SIGNATURES = {name: ((("number", "number") if 4 <= i < 8 else ()), "number")
                   for i, name in enumerate(NAMES)}


@lru_cache(maxsize=8)
def registry(schema):
    out = C.c_void_p()
    if lib().anpm_graph_registry_json(schema.encode("utf-8"), C.byref(out)) < 0:
        raise_native()
    rows = take_json(out)
    return {r["name"]: (tuple(r["inputs"]), r["output"]) for r in rows}


@lru_cache(maxsize=1)
def shared_table_bytes():
    seen = set()

    def size(value):
        if id(value) in seen:
            return 0
        seen.add(id(value))
        result = sys.getsizeof(value)
        if isinstance(value, dict):
            result += sum(size(k) + size(v) for k, v in value.items())
        elif isinstance(value, tuple):
            result += sum(size(v) for v in value)
        return result

    return size(NAMES) + sum(size(registry(schema)) for schema in DIALECT)


def width_for(count):
    if 1 <= count <= 256:
        return 1
    if 256 < count <= 65536:
        return 2
    if 65536 < count <= 2**32:
        return 4
    raise ValueError("Invalid graph size")


def layout(codes, edges):
    w, n, e = C.c_uint32(), C.c_uint32(), C.c_uint32()
    cb = bytes(codes)
    eb = bytes(edges)
    if lib().anpm_graph_layout(cb, len(cb), eb, len(eb), C.byref(w), C.byref(n), C.byref(e)) < 0:
        raise_native()
    return w.value, n.value, e.value


def pack_graph(graph, program):
    if not isinstance(graph, dict) or not isinstance(program, list):
        raise ValueError("Invalid graph output or operation sequence")
    codes_p, edges_p = C.c_void_p(), C.c_void_p()
    codes_n, edges_n = C.c_size_t(), C.c_size_t()
    if lib().anpm_graph_pack(to_json_bytes(graph), to_json_bytes(program),
                             C.byref(codes_p), C.byref(codes_n),
                             C.byref(edges_p), C.byref(edges_n)) < 0:
        raise_native()
    return take_bytes(codes_p, codes_n), take_bytes(edges_p, edges_n)


def unpack_graph(codes, edges):
    cb = bytes(codes)
    eb = bytes(edges)
    out = C.c_void_p()
    if lib().anpm_graph_unpack(cb, len(cb), eb, len(eb), C.byref(out)) < 0:
        raise_native()
    return take_json(out)


def node_encoding(graph, index):
    nodes = graph["nodes"]
    if not 0 <= index < len(nodes):
        raise IndexError(index)
    out = C.c_void_p()
    if lib().anpm_graph_node_encoding(to_json_bytes(graph), index, C.byref(out)) < 0:
        raise_native()
    return take_json(out)
