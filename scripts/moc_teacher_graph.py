"""Compile and execute the arithmetic expression in a completed Inkling answer."""
import ast
import datetime as dt
import hashlib
import operator
from fractions import Fraction
from itertools import product

from moc_percentage import oracle, UNIT, UNITS
from moc_temperature import display
import re


SCHEMA = "anpm.expression-dag.v1"
POLICY = "percentage-equation-v1"
OPS = {ast.Add: "add", ast.Sub: "subtract", ast.Mult: "multiply", ast.Div: "divide"}
FUNCTION = {"add": operator.add, "subtract": operator.sub, "multiply": operator.mul, "divide": operator.truediv}
SIGNS = {"add": "+", "subtract": "−", "multiply": "×", "divide": "/"}
B, R, ONE, HUNDRED = ("base",), ("rate",), ("constant", "1"), ("constant", "100")
FRACTION = ("divide", R, HUNDRED)


def literal_roles(value, bindings):
    base, rate = Fraction(bindings["base"]), Fraction(bindings["rate"])
    roles = [(base, B), (rate, R), (1, ONE), (100, HUNDRED), (rate / 100, FRACTION)]
    if bindings["operation"] in ("remaining", "increased_final"):
        sign = "subtract" if bindings["operation"] == "remaining" else "add"
        roles.append((FUNCTION[sign](1, rate / 100), (sign, ONE, FRACTION)))
    return [node for number, node in roles if number == value]


def alternatives(node, expression, bindings):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        value = ast.get_source_segment(expression, node)
        if re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?", value):
            return literal_roles(Fraction(value), bindings)
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        left, right = [alternatives(part, expression, bindings) for part in (node.left, node.right)]
        if len(left) * len(right) > 256:
            raise ValueError("Too many possible argument assignments")
        return [(OPS[type(node.op)], x, y) for x, y in product(left, right)]
    raise ValueError("Unsupported term in teacher equation")


def polynomial(tree):
    """Exact coefficients of base^i * rate^j. Permit division only by a nonzero scalar."""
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
                key = (i+k, j+l)
                result[key] = result.get(key, 0) + x*y
    else:
        result = a.copy()
        for k, v in b.items():
            result[k] = FUNCTION[op](result.get(k, 0), v)
    return {k: v for k, v in result.items() if v}


def expected_coefficients(operation):
    if operation == "amount_lost":
        return {(1, 1): Fraction(1, 100)}
    return {(1, 0): 1, (1, 1): {"remaining": -1, "increased_final": 1}[operation] * Fraction(1, 100)}


def pack(tree):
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


def execute(graph, bindings, observe=None):
    nodes = graph["nodes"]
    if graph.get("schema") != SCHEMA or not 1 <= len(nodes) <= 32 or graph["output"] != len(nodes)-1:
        raise ValueError("Unsupported or incomplete numerical graph")
    values, expressions = [], []
    for i, node in enumerate(nodes):
        op, refs = node["op"], node["inputs"]
        if op in FUNCTION:
            if len(refs) != 2 or any(type(r) != int or not 0 <= r < i for r in refs):
                raise ValueError("Invalid operand edge")
            a, b = refs
            value = FUNCTION[op](values[a], values[b])
            expression = f"({expressions[a]} {SIGNS[op]} {expressions[b]})"
        elif not refs and (op in ("base", "rate") or op == "constant" and node.get("value") in ("1", "100")):
            value = Fraction(node["value"] if op == "constant" else bindings[op])
            expression = display(value)
        else:
            raise ValueError("Unsupported arithmetic node")
        if observe:
            observe(f"node_{i}_{op}", {"node": i, "operation": op, "operand_nodes": refs,
                    "input_value": [display(values[r]) for r in refs], "output_value": display(value),
                    "source": "compiled Inkling equation"})
        values.append(value)
        expressions.append(expression)
    amount = display(values[-1])
    unit = bindings["unit"]
    return f"{amount}{(' '+unit) if unit else ''}. {expressions[-1]} = {amount}.", values[-1]


def compile_teacher(teacher, bindings, observe=None):
    if teacher.get("route") != "inkling" or teacher.get("finish_reason") != "eos" or teacher.get("prompt_rows", 0) <= 0:
        raise ValueError("A completed Inkling forward pass is required")
    lines = [s.strip().rstrip(".") for s in teacher["answer"].strip().splitlines() if s.strip()]
    if len(lines) != 2 or len(lines[1]) > 256 or lines[1].count("=") != 1:
        raise ValueError("Expected a result with units and one short numerical equation")
    source, result = lines[1].split("=")
    expected = oracle(bindings)
    for i, part in enumerate((lines[0], result.strip())):
        m = re.fullmatch(rf"([0-9]{{1,20}}(?:\.[0-9]{{1,16}})?)(?:\s+({UNIT}))?", part, re.I)
        if (not m or Fraction(m[1]) != expected or (i == 0 and bool(bindings["unit"]) != bool(m[2]))
                or m[2] and UNITS[m[2].casefold()] != bindings["unit"]):
            raise ValueError("Teacher output disagrees with the numerical or unit contract")
    expression = source.translate(str.maketrans({"×": "*", "÷": "/", "−": "-"})).strip()
    try:
        root = ast.parse(expression, mode="eval").body
    except SyntaxError as exc:
        raise ValueError("Invalid teacher equation") from exc
    if sum(1 for _ in ast.walk(root)) > 32:
        raise ValueError("Teacher expression exceeds the proof budget")
    target = expected_coefficients(bindings["operation"])
    for tree in alternatives(root, expression, bindings):
        try:
            coefficients = polynomial(tree)
        except ValueError:
            continue
        if coefficients == target:
            break
    else:
        raise ValueError("No argument assignment proves this operation for varying base and rate")
    graph = pack(tree)
    if execute(graph, bindings, observe)[1] != expected:
        raise ValueError("Compiled graph failed the original arithmetic check")
    evidence = {"teacher_request_id": teacher["id"], "teacher_finish": "eos",
                "validated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "teacher_answer_sha256": hashlib.sha256(teacher["answer"].encode()).hexdigest(),
                "teacher_equation": lines[1], "teacher_bindings": dict(bindings),
                "source": "visible teacher equation", "lifting": "Matched literals to input roles and normalized rate factors",
                "proof": "Exact polynomial identity in base and rate, with constant nonzero divisors",
                "request_check": "passed"}
    return graph, evidence
