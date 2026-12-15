"""Packed node opcodes and ordered operand indices. Disk opcode order is append-only."""

from functools import lru_cache
import sys


EXPRESSION = "anpm.expression-dag.v1"
GROUNDED = "anpm.grounded-dag.v1"
CLARIFICATION = "anpm.clarification-dag.v1"
DIALECT = {EXPRESSION: 0, GROUNDED: 128, CLARIFICATION: 64}
SCHEMAS = {tag: schema for schema, tag in DIALECT.items()}
NAMES = ("base", "rate", "1", "100", "add", "subtract", "multiply", "divide", "parameter",
         "whole", "per_unit", "share")
EXPR_SIGNATURES = {name: ((("number", "number") if 4 <= i < 8 else ()), "number")
                   for i, name in enumerate(NAMES)}


def registry(schema):
    if schema == EXPRESSION:
        return EXPR_SIGNATURES
    if schema == GROUNDED:
        from moc_grounded_ops import CODEC_OPS
        return CODEC_OPS
    if schema == CLARIFICATION:
        from moc_clarification import SIGNATURES
        return SIGNATURES
    raise ValueError("Unknown graph schema")


@lru_cache(maxsize=1)
def shared_table_bytes():
    """Size of distinct Python objects reachable from the opcode tables and name tuple."""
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
    if count <= 65536 and count > 0:
        return 2
    if 65536 < count <= 2**32:
        return 4
    raise ValueError("Invalid graph size")


def layout(codes, edges):
    if not codes:
        raise ValueError("Missing graph header")
    if codes[0] & 192 not in SCHEMAS:
        raise ValueError("Unknown packed graph dialect")
    width = codes[0] & 63
    if width not in (1, 2, 4) or len(codes) <= 1 + width or len(edges) % width:
        raise ValueError("Invalid packed graph dimensions")
    return width, len(codes)-1-width, len(edges)//width


def pack_graph(graph, program):
    schema = graph["schema"]
    signatures = registry(schema)
    indices = {name: i for i, name in enumerate(signatures)}
    nodes, output = graph["nodes"], graph["output"]
    if (not isinstance(nodes, list) or type(output) is not int or not 0 <= output < len(nodes)
            or program != [node["op"] for node in nodes]):
        raise ValueError("Invalid graph output or operation sequence")
    width = width_for(len(nodes))
    codes = bytearray([width | DIALECT[schema]])
    codes.extend(output.to_bytes(width, "little"))
    edges, types = bytearray(), []
    for index, node in enumerate(nodes):
        name = node["op"]
        if schema == EXPRESSION and name == "constant":
            if node.get("value") not in ("1", "100") or set(node) != {"op", "inputs", "value"}:
                raise ValueError("Unsupported expression literal")
            name = node["value"]
        elif set(node) != {"op", "inputs"} or (schema == EXPRESSION and name in ("1", "100")):
            raise ValueError("Unexpected node fields")
        if name not in signatures:
            raise ValueError("Unsupported operation")
        inputs, out_type = signatures[name]
        refs = node["inputs"]
        if not isinstance(refs, list) or len(refs) != len(inputs):
            raise ValueError("Incorrect number of operands")
        for ref, expected in zip(refs, inputs):
            if type(ref) is not int or not 0 <= ref < index or types[ref] != expected:
                raise ValueError("Invalid operand reference or type")
            edges.extend(ref.to_bytes(width, "little"))
        types.append(out_type)
        codes.append(indices[name])
    return bytes(codes), bytes(edges)


def unpack_graph(codes, edges):
    width, count, _ = layout(codes, edges)
    schema = SCHEMAS[codes[0] & 192]
    signatures = registry(schema)
    names = tuple(signatures)
    output = int.from_bytes(codes[1:1+width], "little")
    if output >= count:
        raise ValueError("Invalid graph output")
    nodes, cursor = [], 0
    for opcode in codes[1+width:]:
        if opcode >= len(names):
            raise ValueError("Unknown opcode")
        name = names[opcode]
        end = cursor + len(signatures[name][0])*width
        if end > len(edges):
            raise ValueError("Truncated operands")
        refs = [int.from_bytes(edges[p:p+width], "little") for p in range(cursor,end,width)]
        node = {"op": name, "inputs": refs}
        if schema == EXPRESSION and name in ("1", "100"):
            node.update(op="constant", value=name)
        nodes.append(node)
        cursor = end
    if cursor != len(edges):
        raise ValueError("Surplus operand bytes")
    return {"schema": schema, "output": output, "nodes": nodes}


def node_encoding(graph, index):
    """Bytes from the current encoder for this inspected node, excluding the shared header."""
    nodes = graph["nodes"]
    codes, edges = pack_graph(graph, [node["op"] for node in nodes])
    width, count, _ = layout(codes, edges)
    if not 0 <= index < count:
        raise IndexError(index)
    first = width * sum(len(node["inputs"]) for node in nodes[:index])
    size = width * len(nodes[index]["inputs"])
    return {"opcode": codes[1+width+index], "operand_width_bytes": width,
            "edge_bytes_hex": edges[first:first+size].hex(" "), "storage_bytes": 1+size}
