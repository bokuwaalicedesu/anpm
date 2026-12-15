"""Three quantities, where two rates share a denominator with the third amount."""

import hashlib
import re

from moc_count_lesson import unit_forms
from moc_receipt_algebra import run as postfix

VERSION = "three-port-expression.v1"
GRAPH = dict(domain="basic_math", operation="three_port_expression", policy=VERSION)
FRAME = dict(domain="basic_math", operation="three_port_binding", policy=VERSION)
ALPHABET = re.compile(r"[A-Za-z0-9 .,'?/:!\-\n]{25,700}\Z")
TERM = re.compile(
    r"\b([1-9][0-9]{0,5}) +([a-z]{2,20})(?:(?: +per +|/)([a-z]{2,20}))?\b"
)
LABEL = re.compile(r"[A-Za-z][A-Za-z ']{0,39}\Z")


def parse(question):
    if (
        not isinstance(question, str)
        or not question.strip().endswith("?")
        or question.count("?") != 1
        or not ALPHABET.fullmatch(question)
    ):
        return
    if len(re.findall(r"[0-9]+", question)) != 3:
        return
    ports, rates, scalars = [], [], []
    first = 0
    parts = []
    for i, token in enumerate(TERM.finditer(question)):
        if question[: token.start()].rstrip().endswith(("-", "/", "+", ".")):
            return
        amount, number_unit, denominator = token.groups()
        unit = unit_forms(number_unit)[0]
        if denominator:
            den = unit_forms(denominator)[0]
            rates.append((i, unit, den))
        else:
            scalars.append((i, unit))
        ports.append(
            dict(
                start=token.start(1),
                end=token.end(1),
                value=int(amount),
                unit=question[token.start(2) : token.end()],
                base=number_unit,
                base_end=token.end(2),
            )
        )
        parts.extend((question[first : token.start()], "#" + unit))
        first = token.end(2)
    if len(rates) != 2 or len(scalars) != 1:
        return
    a, u, d = rates[0]
    b, v, e = rates[1]
    c, w = scalars[0]
    if u == d or u != v or d != e or d != w:
        return
    parts.append(question[first:])
    surface = " ".join("".join(parts).split())
    key = dict(FRAME, form=hashlib.sha256(surface.encode()).hexdigest())
    return key, ports, (a, b, c), unit_forms(u)


def substitute(question, values):
    parsed = parse(question)
    if not parsed or len(values) != 3:
        raise ValueError("No typed inputs.")
    # Synthetic inputs are ordered by the two rates and their common amount.
    key, ports, order, _ = parsed
    assigned = dict(zip(order, values))
    for i in reversed(range(3)):
        port, number = ports[i], assigned[i]
        unit = unit_forms(port["base"])[int(number != 1)]
        question = (
            question[: port["start"]]
            + str(number)
            + " "
            + unit
            + question[port["base_end"] :]
        )
    changed = parse(question)
    if not changed or changed[0] != key:
        raise ValueError("Could not preserve the source frame.")
    return question


def programs(order):
    # Leaf identity is its position in the source. Dimension checking leaves
    # four distinct operations on the two equally dimensioned quantities.
    a, b, c = order
    return tuple(
        bytes((x, y, opcode, c, 34))
        for x, y, opcode in (
            (a, b, 32),
            (a, b, 33),
            (b, a, 33),
            (a, b, 36),
        )
    )


def supported_code(code):
    return (
        isinstance(code, bytes)
        and len(code) == 5
        and {code[0], code[1], code[3]} == {0, 1, 2}
        and code[2] in (32, 33, 36)
        and code[-1] == 34
    )


def graph(code):
    if not supported_code(code):
        raise ValueError("Invalid three-argument program.")
    return dict(GRAPH, postfix=code.hex())


def evaluate(code, ports):
    if not supported_code(code):
        raise ValueError("Invalid three-argument program.")
    vals = [p["value"] for p in ports]
    if len(vals) != 3 or any(
        type(v) is not int or not (1 <= v <= 999999) for v in vals
    ):
        raise ValueError("Out-of-domain integer.")
    if code[2] == 36:
        # Magnitude of the difference, followed by a positive multiplier.
        return abs(int(postfix(code[:2] + bytes([33]) + code[3:], vals)))
    return int(postfix(code, vals))


def infer(order, probes):
    return [
        code
        for code in programs(order)
        if all(evaluate(code, parse(p["prompt"])[1]) == p["value"] for p in probes)
    ]
