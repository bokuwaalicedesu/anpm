"""Bind and validate a bounded, parameterized unit-conversion skill."""
import ast
import datetime as dt
from fractions import Fraction
import hashlib
from pathlib import Path
import re

BANK = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
NUMBER = r"[+-]?[0-9]{1,6}(?:\.[0-9]{1,6})?"
UNIT = r"(?:degrees?\s+|°\s*)?(?:celsius|fahrenheit|[cf])"
SOURCE = rf"(?P<number>{NUMBER})\s*(?P<source>{UNIT})"
TARGET = rf"(?P<target>{UNIT})"
WORK = (r"(?P<work>(?:\s*,?\s+and\s+|[.?!]\s+)(?:explain (?:how you converted it|"
        r"the conversion)|show (?:your|the) (?:work|calculation)))?")
PATTERNS = tuple(re.compile(s + WORK + r"[.?!]?", re.I | re.ASCII) for s in (
    rf"(?:the (?:dial|thermometer) reads|the temperature is)\s+{SOURCE}[.]\s+"
    rf"(?:give|tell me) the {TARGET} equivalent",
    rf"(?:please\s+)?convert\s+{SOURCE}\s+(?:to|into)\s+{TARGET}",
    rf"what is\s+{SOURCE}\s+in\s+{TARGET}",
))
STEPS = {"C": ("scale_to_fahrenheit", "add_fahrenheit_offset"),
         "F": ("remove_fahrenheit_offset", "scale_to_celsius")}
TYPES = {"scale_to_fahrenheit": ("Celsius", "Fahrenheit difference"),
         "add_fahrenheit_offset": ("Fahrenheit difference", "Fahrenheit"),
         "remove_fahrenheit_offset": ("Fahrenheit", "Fahrenheit difference"),
         "scale_to_celsius": ("Fahrenheit difference", "Celsius")}


def unit(text):
    return re.sub(r"^(?:degrees?\s+|°\s*)", "", text, flags=re.I)[0].upper()


def bind(prompt):
    text = " ".join(prompt.strip().split())
    for pattern in PATTERNS:
        match = pattern.fullmatch(text)
        if match:
            src, dst = unit(match["source"]), unit(match["target"])
            if src != dst:
                return {"number": match["number"], "source_unit": src, "target_unit": dst,
                        "presentation": "worked" if match["work"] else "value"}
    return None


def contract(bindings):
    return {"domain": "temperature_conversion", "bank": BANK, "policy": "temperature-teacher-v1",
            "source_unit": bindings["source_unit"], "target_unit": bindings["target_unit"],
            "format": bindings["presentation"], "arguments": ["source temperature"]}


def compose(bindings):
    render = "render_conversion_work" if bindings["presentation"] == "worked" else "render_temperature"
    return [*STEPS[bindings["source_unit"]], render]


def display(value):
    """Use a terminating decimal when possible and an exact fraction otherwise."""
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


def execute(program, bindings, observe=None):
    if list(program) != compose(bindings):
        raise ValueError("The stored operation sequence does not match the bound temperature contract.")
    start = Fraction(bindings["number"])
    value = start
    for op in program:
        before = value
        if op == "scale_to_fahrenheit":
            value *= Fraction(9, 5)
        elif op == "add_fahrenheit_offset":
            value += 32
        elif op == "remove_fahrenheit_offset":
            value -= 32
        elif op == "scale_to_celsius":
            value *= Fraction(5, 9)
        else:
            src, dst = bindings["source_unit"], bindings["target_unit"]
            a, b = display(start), display(value)
            answer = f"{a} °{src} = {b} °{dst}."
            if op == "render_conversion_work":
                expression = f"({a} × 9/5) + 32" if src == "C" else f"({a} − 32) × 5/9"
                answer += f" {expression} = {b}."
            if observe:
                observe(op, {"input_type": "source and converted temperature", "input_value": [a, b],
                             "output_type": "text", "output_value": answer, "source": "supplied skill"})
            return answer, value
        if observe:
            first, last = TYPES[op]
            observe(op, {"input_type": first, "input_value": display(before), "output_type": last,
                         "output_value": display(value), "source": "supplied skill"})


def oracle(source, x):
    """Interpolate between the published freezing and boiling points of water."""
    lo, hi, other_lo, other_hi = (0, 100, 32, 212) if source == "C" else (32, 212, 0, 100)
    return other_lo + (x - lo) * (other_hi - other_lo) / (hi - lo)


def arithmetic(text, values):
    """Evaluate short exact-number proofs over supplied names and four arithmetic operators."""
    if len(text) > 110 or not re.fullmatch(r"[CF0-9+*/.()\s-]+", text):
        raise ValueError("Unrecognized expression in teacher explanation")
    tree = ast.parse(text.strip(), mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 45:
        raise ValueError("Teacher expression exceeds the proof grammar")
    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            literal = ast.get_source_segment(text.strip(), node)
            return Fraction(literal)
        if isinstance(node, ast.Name) and node.id in values:
            return values[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            x = evaluate(node.operand)
            return x if isinstance(node.op, ast.UAdd) else -x
        if isinstance(node, ast.BinOp):
            a, b = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Div):
                return a / b
        raise ValueError("Unsupported teacher arithmetic")
    return evaluate(tree.body)


METHODS = {"C": {"C*9/5+32", "C*1.8+32", "9/5*C+32", "1.8*C+32"},
           "F": {"(F-32)*5/9", "(F-32)/1.8", "(F-32)*5/9"}}


def check_teacher(answer, bindings, expected):
    # Accept short verifiable equation-style answers; ambiguous natural-language proofs stay with Inkling.
    src, dst = bindings["source_unit"], bindings["target_unit"]
    x = Fraction(bindings["number"])
    text = answer.replace("**", "").replace("×", "*").replace("÷", "/").replace("−", "-")
    text = re.sub(r"\bcelsius\b", "C", text, flags=re.I)
    text = re.sub(r"\bfahrenheit\b", "F", text, flags=re.I)
    target_seen = False
    method_seen = False
    term = rf"({NUMBER}(?:/[0-9]+)?)\s*°?\s*([CF])"
    for part in re.split(r"[;\n]+|(?<!\.)\.(?=\s|$)", text):
        part = re.sub(r"^\s*(?:conversion:|formula:|then\s+)\s*", "", part, flags=re.I).strip()
        if not part:
            continue
        pair = re.fullmatch(term + r"\s*=\s*" + term, part)
        solo = re.fullmatch(term, part)
        if pair or solo:
            terms = [pair.groups()[:2], pair.groups()[2:]] if pair else [solo.groups()]
            for number, label in terms:
                if Fraction(number) != {src: x, dst: expected}[label]:
                    raise ValueError("Conflicting temperature in teacher answer")
                target_seen |= label == dst
            continue
        expressions = [s.strip() for s in part.split("=")]
        if len(expressions) < 2 or any(not s for s in expressions):
            raise ValueError("Teacher explanation falls outside the equation verifier")
        compact = re.sub(r"\s+", "", expressions[1]).replace(f"({src}*9/5)", f"{src}*9/5")
        if len(expressions) == 2 and expressions[0] == dst and compact in METHODS[src]:
            method_seen = True
            continue
        try:
            results = [arithmetic(s, {}) for s in expressions]
        except (SyntaxError, ZeroDivisionError) as exc:
            raise ValueError("Invalid arithmetic in teacher explanation") from exc
        if len(set(results)) != 1:
            raise ValueError("Incorrect arithmetic in teacher explanation")
        # A worked substitution can supply the method instead of a symbolic formula.
        decoded = re.sub(r"\s+", "", expressions[0])
        for form in METHODS[src]:
            if decoded == form.replace(src, bindings["number"]) and results[0] == expected:
                method_seen = True
    if not target_seen or (bindings["presentation"] == "worked" and not method_seen):
        raise ValueError("A verified target-unit result and any requested conversion method are required")


def validate(program, bindings, teacher, observe):
    if teacher.get("route") != "inkling" or teacher["prompt_rows"] <= 0:
        raise ValueError("Expected ordinary Inkling inference with evaluated positions")
    src = bindings["source_unit"]
    expected = oracle(src, Fraction(bindings["number"]))
    check_teacher(teacher["answer"], bindings, expected)
    if execute(program, bindings, observe)[1] != expected:
        raise ValueError("Skill result differs from the independent two-point oracle")
    checks = []
    for n in ("-40", "0", "22.5", "100"):
        changed = {**bindings, "number": n}
        result = execute(program, changed)[1]
        if result != oracle(src, Fraction(n)):
            raise ValueError("Skill failed a changed-input check")
        checks.append({"number": n, "source_unit": src, "expected": display(result)})
    return {"teacher_request_id": teacher["id"], "teacher_finish": "eos",
            "validated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "teacher_answer_sha256": hashlib.sha256(teacher["answer"].encode()).hexdigest(),
            "oracle": "exact two-point interpolation from 0 °C = 32 °F and 100 °C = 212 °F",
            "request_check": "passed", "changed_inputs": checks}
