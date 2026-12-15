"""Bind and validate a bounded, parameterized unit-conversion skill (backed by C++20 libanpm_domains_core.so)."""
import ast
import ctypes as C
from fractions import Fraction
import re

from moc_native_domains_core import lib, raise_core, take_json, to_json_bytes

BANK = "210e79faa5a61e78e148f8dd287372a7ac5d57acd9e1785aa541267543be273f"
STEPS = {
    "C": ("scale_to_fahrenheit", "add_fahrenheit_offset"),
    "F": ("remove_fahrenheit_offset", "scale_to_celsius"),
}
TYPES = {
    "scale_to_fahrenheit": ("Celsius", "Fahrenheit difference"),
    "add_fahrenheit_offset": ("Fahrenheit difference", "Fahrenheit"),
    "remove_fahrenheit_offset": ("Fahrenheit", "Fahrenheit difference"),
    "scale_to_celsius": ("Fahrenheit difference", "Celsius"),
}


def display(value):
    """Use a terminating decimal when possible and an exact fraction otherwise."""
    value = Fraction(value)
    d = value.denominator
    places = 0
    for base in (2, 5):
        count = 0
        while d % base == 0:
            d //= base
            count += 1
        places = max(places, count)
    if d != 1:
        return str(value)
    sign = "-" if value < 0 else ""
    digits = str(abs(value.numerator) * 10**places // value.denominator).zfill(places + 1)
    return sign + (digits[:-places] + "." + digits[-places:] if places else digits)


def arithmetic(expression, names):
    if len(expression) > 110 or not re.fullmatch(r"[CF0-9+*/.()\-\s]+", expression):
        raise ValueError("Unrecognized expression in teacher explanation")
    tree = ast.parse(expression, mode="eval").body
    ops = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
    }

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return Fraction(str(node.value))
        if isinstance(node, ast.Name) and node.id in names:
            return names[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](evaluate(node.left), evaluate(node.right))
        raise ValueError("Unsupported operation in teacher explanation")

    return evaluate(tree)


def bind(prompt):
    if not isinstance(prompt, str):
        return None
    out = C.c_void_p()
    rc = lib().anpm_temp_bind(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    return take_json(out) if rc == 1 else None


def contract(bindings):
    out = C.c_void_p()
    if lib().anpm_temp_contract(to_json_bytes(bindings), C.byref(out)) != 1:
        raise_core(ValueError)
    return take_json(out)


def compose(bindings):
    out = C.c_void_p()
    if lib().anpm_temp_compose(to_json_bytes(bindings), C.byref(out)) != 1:
        raise_core(ValueError)
    return take_json(out)


def oracle(source, x=None):
    if x is None and isinstance(source, dict):
        src = source["source_unit"]
        val = Fraction(source["number"])
    else:
        src = source
        val = Fraction(x)
    lo, hi, other_lo, other_hi = (0, 100, 32, 212) if src == "C" else (32, 212, 0, 100)
    return other_lo + (val - lo) * (other_hi - other_lo) / (hi - lo)


def check_teacher(answer, bindings, expected=None):
    prog = compose(bindings)
    teacher = {"route": "inkling", "finish_reason": "eos", "prompt_rows": 1, "id": "check", "answer": answer}
    out = C.c_void_p()
    rc = lib().anpm_temp_validate(
        to_json_bytes(prog), to_json_bytes(bindings), to_json_bytes(teacher), C.byref(out)
    )
    if rc != 1:
        raise_core(ValueError)
    take_json(out)


def execute(program, bindings, observe=None):
    out = C.c_void_p()
    if lib().anpm_temp_execute(to_json_bytes(list(program)), to_json_bytes(bindings), C.byref(out)) != 1:
        raise_core(ValueError)
    data = take_json(out)
    if observe:
        for step in data.get("trace", ()):
            observe(step["op"], step["details"])
    return data["answer"], Fraction(int(data["numerator"]), int(data["denominator"]))


def validate(program, bindings, teacher, observe):
    out = C.c_void_p()
    rc = lib().anpm_temp_validate(
        to_json_bytes(list(program)),
        to_json_bytes(bindings),
        to_json_bytes(teacher),
        C.byref(out),
    )
    if rc != 1:
        raise_core(ValueError)
    evidence = take_json(out)
    if observe:
        execute(program, bindings, observe)
    return evidence
