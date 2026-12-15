"""Compile and execute the arithmetic expression in a completed Inkling answer (C++20 libanpm_domains_core.so)."""
import ast
import ctypes as C
from fractions import Fraction
import operator

from moc_native_domains_core import lib, raise_core, take_json, to_json_bytes
from moc_percentage import UNIT, UNITS, oracle
from moc_temperature import display

SCHEMA = "anpm.expression-dag.v1"
POLICY = "percentage-equation-v1"
OPS = {ast.Add: "add", ast.Sub: "subtract", ast.Mult: "multiply", ast.Div: "divide"}
FUNCTION = {"add": operator.add, "subtract": operator.sub, "multiply": operator.mul, "divide": operator.truediv}
SIGNS = {"add": "+", "subtract": "−", "multiply": "×", "divide": "/"}
B, R, ONE, HUNDRED = ("base",), ("rate",), ("constant", "1"), ("constant", "100")
FRACTION = ("divide", R, HUNDRED)


def polynomial(tree):
    op = tree[0]
    if op in ("base", "rate", "constant"):
        if op == "constant":
            return {(0, 0): Fraction(tree[1])}
        return {((1, 0) if op == "base" else (0, 1)): Fraction(1)}
    a, b = polynomial(tree[1]), polynomial(tree[2])
    result = {}
    if op == "divide":
        if set(b) != {(0, 0)}:
            raise ValueError("Variable or zero divisor")
        result = {k: v / b[(0, 0)] for k, v in a.items()}
    elif op == "multiply":
        for (i, j), x in a.items():
            for (k, l), y in b.items():
                key = (i + k, j + l)
                result[key] = result.get(key, 0) + x * y
    else:
        result = a.copy()
        for k, v in b.items():
            result[k] = result.get(k, 0) + (v if op == "add" else -v)
    return {k: v for k, v in result.items() if v != 0}


def expected_coefficients(operation):
    if operation == "amount_lost":
        return {(1, 1): Fraction(1, 100)}
    sign = -1 if operation == "remaining" else 1
    return {(1, 0): Fraction(1), (1, 1): Fraction(sign, 100)}


def pack(tree):
    """Flatten a nested tuple expression tree into an indexed expression DAG."""
    nodes, index = [], {}

    def visit(term):
        if term not in index:
            op = term[0]
            record = {"op": op, "inputs": [visit(x) for x in term[1:]] if op in FUNCTION else []}
            if op == "constant":
                record["value"] = term[1]
            index[term] = len(nodes)
            nodes.append(record)
        return index[term]

    output = visit(tree)
    return {"schema": SCHEMA, "nodes": nodes, "output": output}


def _norm_bindings(bindings):
    out = {}
    for k, v in dict(bindings).items():
        if isinstance(v, Fraction):
            out[k] = str(v) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"
        else:
            out[k] = v
    return out


def compile_teacher(teacher, bindings, observe=None):
    out = C.c_void_p()
    rc = lib().anpm_teacher_graph_compile(to_json_bytes(teacher), to_json_bytes(_norm_bindings(bindings)), C.byref(out))
    if rc != 1:
        raise_core(ValueError)
    data = take_json(out)
    if observe:
        for step in data.get("trace", ()):
            observe(step["op"], step["details"])
    return data["graph"], data["evidence"]


def execute(graph, bindings, observe=None):
    graph_obj = graph if isinstance(graph.get("nodes"), list) else {**graph, "nodes": list(graph["nodes"])}
    out = C.c_void_p()
    rc = lib().anpm_teacher_graph_execute(to_json_bytes(graph_obj), to_json_bytes(_norm_bindings(bindings)), C.byref(out))
    if rc != 1:
        raise_core(ValueError)
    data = take_json(out)
    if observe:
        for step in data.get("trace", ()):
            observe(step["op"], step["details"])
    return data["answer"], Fraction(int(data["numerator"]), int(data["denominator"]))
