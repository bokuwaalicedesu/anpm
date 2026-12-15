"""Lift an observed arithmetic equation to two numerical input slots and qualify it."""
import ast
from fractions import Fraction
import hashlib
from itertools import product
import re

from moc_teacher_graph import (B, R, ONE, HUNDRED, FRACTION, FUNCTION, OPS, pack, polynomial)
from moc_temperature import display

NUMBER = r"[0-9]{1,9}(?:\.[0-9]{1,6})?"
OPERATIONS = {
    "flat_fee": {"quantity": "USD", "inputs": ["amount", "fee"], "title": "Fixed handling fee"},
    "discount": {"quantity": "percent", "inputs": ["amount", "percentage"], "title": "Percentage discount"},
}
CHALLENGES = (("0", "0"), ("41", "0"), ("32", "5"), ("17.50", "10"), ("11", "100"))


def contract(op):
    return {"domain": "purchase_adjustment", "operation": op, "policy": "observed-money-equation-v1",
            "format": "amount_USD", "arguments": OPERATIONS[op]["inputs"]}


def expected(op, base, parameter):
    if op == "flat_fee":
        return base + parameter
    if op == "discount":
        return base * (100 - parameter) / 100
    raise ValueError("Unknown monetary operation")


def cents(value):
    """Round only the final USD presentation to cents, half up; execution stays exact."""
    pennies = value * 100 + Fraction(1, 2)
    units = pennies.numerator // pennies.denominator
    return f"{units // 100}.{units % 100:02d}"


def scalar_answer(text):
    lines = text.strip().splitlines()
    if lines:
        match = re.fullmatch(rf"(?:USD\s+|\$)({NUMBER})\.?", lines[0].strip(), re.I)
        if match:
            return cents(Fraction(match[1]))
    raise ValueError("Expected a visible USD total on the first answer line")


def scalar_tree(tree, base, parameter):
    if tree == B:
        return base
    if tree == R:
        return parameter
    if tree[0] == "constant":
        return Fraction(tree[1])
    a = scalar_tree(tree[1], base, parameter)
    b = scalar_tree(tree[2], base, parameter)
    return FUNCTION[tree[0]](a, b)


def interpretations(node, expr, roles):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        token = ast.get_source_segment(expr, node)
        if re.fullmatch(NUMBER, token):
            return [tree for value, tree in roles if value == Fraction(token)]
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        left = interpretations(node.left, expr, roles)
        right = interpretations(node.right, expr, roles)
        if len(left) * len(right) > 256:
            raise ValueError("The equation has too many possible literal assignments")
        return [(OPS[type(node.op)], a, b) for a, b in product(left, right)]
    raise ValueError("The equation contains an unsupported term")


def target_polynomial(op):
    if op == "flat_fee":
        return {(1, 0): 1, (0, 1): 1}
    return {(1, 0): 1, (1, 1): Fraction(-1, 100)}


def matches_proof(tree, op):
    try:
        return polynomial(tree) == target_polynomial(op)
    except (ZeroDivisionError, ValueError):
        return False


def alternatives(tree):
    """Type-compatible local alternatives: replace/reverse one binary operation at a time."""
    if tree[0] not in FUNCTION:
        return set()
    op, left, right = tree
    pool = {(choice, a, b) for choice in FUNCTION for a, b in ((left, right), (right, left))}
    pool.update((op, other, right) for other in alternatives(left))
    pool.update((op, left, other) for other in alternatives(right))
    return pool


def matching(tree, x, p, answer):
    try:
        return scalar_tree(tree, x, p) == answer
    except ZeroDivisionError:
        return False


def compile_equation(example, response):
    if (response.get("finish_reason") not in ("eos", "stop")
            or not response.get("prompt_rows") or not response.get("id")):
        raise ValueError("A completed teacher call with model positions and request ID is required")
    op = example["operation"]
    base, param = Fraction(example["base"]), Fraction(example["parameter"])
    text = response["answer"]
    total = expected(op, base, param)
    if scalar_answer(text) != cents(total):
        raise ValueError("Inkling's returned amount failed the independent currency check")
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if len(lines) != 2 or len(lines[1]) > 200 or lines[1].count("=") != 1:
        raise ValueError("Expected one visible arithmetic equation after the answer")
    expr, rhs = (s.strip() for s in lines[1].split("="))
    rhs_match = re.fullmatch(rf"(?:USD\s+|\$)?({NUMBER})(?:\s+USD)?\.?", rhs, re.I)
    if not rhs_match or Fraction(rhs_match[1]) != total:
        raise ValueError("The equation right-hand side failed the numerical check")
    expr = expr.translate(str.maketrans({"×": "*", "÷": "/", "−": "-"}))
    roles = [(base, B), (param, R), (Fraction(1), ONE), (Fraction(100), HUNDRED)]
    if op == "discount":
        roles.extend([(param/100, FRACTION), ((100-param)/100, ("subtract", ONE, FRACTION))])
    try:
        expression = ast.parse(expr, mode="eval").body
    except SyntaxError as exc:
        raise ValueError("Unparseable teacher equation") from exc
    if sum(1 for _ in ast.walk(expression)) > 32:
        raise ValueError("Teacher equation exceeds the graph size budget")
    lifts = interpretations(expression, expr, roles)
    tree = next((t for t in lifts if matches_proof(t, op)), None)
    if tree is None:
        raise ValueError("No role assignment for the observed equation proves the requested operation")
    probes = [(Fraction(x), Fraction(p)) for x, p in CHALLENGES]
    checks = [{"base": display(x), "parameter": display(p), "expected": display(expected(op, x, p)),
               "actual": display(scalar_tree(tree, x, p))} for x, p in probes]
    if any(c["actual"] != c["expected"] for c in checks):
        raise ValueError("Candidate failed the changed-input qualification")
    pool = alternatives(tree) | {tree}
    fits_sample = [t for t in pool if matching(t, base, param, total)]
    fits_changed = [t for t in fits_sample if all(matching(t,x,p,expected(op,x,p)) for x,p in probes)]
    diagnostics = {"grammar": "Observed tree plus all single-operation substitutions and operand reversals",
                   "type_compatible": len(pool), "fit_teacher_number": len(fits_sample),
                   "fit_changed_inputs": len(fits_changed), "polynomial_equivalent": sum(matches_proof(t, op) for t in fits_changed),
                   "literal_assignments": len(lifts), "checks": checks}
    graph = pack(tree)
    for node in graph["nodes"]:
        if node["op"] == "rate":
            node["op"] = "parameter"
    provenance = {"source": "visible Inkling equation", "teacher_request_id": response["id"],
                  "teacher_answer_sha256": hashlib.sha256(text.encode()).hexdigest(), "teacher_equation": lines[1],
                  "teacher_inputs": [example["base"], example["parameter"]],
                  "proof": "Exact rational polynomial identity in independent amount and parameter variables",
                  "qualification_cases": len(checks)}
    return graph, provenance, diagnostics
