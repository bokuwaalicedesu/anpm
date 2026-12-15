"""Bind a single percentage change to a typed executable program."""
import ast
import datetime as dt
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
from pathlib import Path
import re

from moc_temperature import BANK as TEMPERATURE_SOURCE, arithmetic, display
from moc_percentage_policy import PERCENT_POLICY

BANK = hashlib.sha256(Path(__file__).read_bytes() + bytes.fromhex(TEMPERATURE_SOURCE)
                      + PERCENT_POLICY.encode("utf-8")).hexdigest()
NUMBER = r"[0-9]{1,7}(?:\.[0-9]{1,4})?"
# An explicit quantity unit is required. Each spelling maps to a canonical display unit.
UNITS = {alias: canonical for canonical, words in {
    "litres": "litres litre liters liter l", "millilitres": "millilitres millilitre milliliters milliliter ml",
    "kg": "kg kilograms kilogram", "grams": "g grams gram", "metres": "m meters meter metres metre",
    "dollars": "dollars dollar usd", "euros": "euros euro eur", "units": "units unit",
    "items": "items item", "boxes": "boxes box", "books": "books book", "tickets": "tickets ticket",
    "bags": "bags bag", "bottles": "bottles bottle", "people": "people persons",
}.items() for alias in words.split()}
UNIT = "(?:" + "|".join(sorted(UNITS, key=len, reverse=True)) + ")"
BASE = rf"(?P<base>{NUMBER})\s*(?P<unit>{UNIT})"
RATE = rf"(?P<rate>{NUMBER})\s*(?:%|per cent|percent)"
SUBJECT = (r"(?:(?:a|an|the|our|my) )?(?:(?:storage|water|fuel|stock|rainwater|retail) )?"
           r"(?:tank|reservoir|container|bucket|barrel|cistern|drum|jar|tub|vat|bin|depot|shop|store|warehouse|library|"
           r"shipment|inventory|stock|supply|account|population|balance|price|quantity|volume|amount|fund|batch|value)")
INITIAL = (rf"{SUBJECT} (?:initially |originally |first )?(?:held|had|holds|has|contained|contains|"
           rf"started (?:with|at)|starts (?:with|at)|began with|begins with|containing|holding|with|was|is|weighed|weighs|cost|costs) ")
LOSS = r"(?P<loss>lost|loses|leaked|leaks|shed|fell by|falls by|dropped by|drops by|decreased by|decreases by|shrank by|was reduced by|is reduced by)"
GAIN = r"(?P<gain>increased by|increases by|rose by|rises by|grew by|grows by|gained|gains|went up by)"
CHANGE = rf"(?:{LOSS}|{GAIN}) {RATE}(?: of (?:its |the )?(?:initial |original |starting )?(?:amount|volume|contents|stock|value))?"
JOIN = r"(?:\s*[,.;]\s*(?:and )?(?:then )?(?:it )?|\s+and (?:then )?(?:it )?|\s+(?:which |that )?)"
SEP = r"[\s,;.?!]+"
ACTION = r"(?:give(?: me)?|calculate|compute|find|determine|report|what (?:is|was|will be|would be))"
WHAT = rf"(?:how much|how many(?: (?P<ask_unit>{UNIT}))?)"
QUESTION = {
    "amount_lost": (
        rf"(?:{WHAT} (?:was (?:lost|removed)|were (?:lost|removed)|is lost|leaked out|(?:did|does) (?:it|the tank) lose|has been lost)|"
        rf"{ACTION} (?:the )?(?:amount|quantity|volume|weight|value|number of units) "
        r"(?:that was |that is )?(?:lost|removed)|what was the loss)"
    ),
    "remaining": (
        rf"(?:{WHAT} (?:(?:is|are|was|were|will be|would be) (?:left|remaining)|remain(?:s|ed)?)|"
        rf"{ACTION} (?:the )?(?:remaining (?:volume|amount|quantity|stock|balance|weight|value|total)|"
        r"(?:amount|volume|quantity|weight|stock) (?:left|remaining)|remainder|final (?:amount|volume|quantity|value)|new (?:amount|volume|quantity|balance|total|value))|what (?:remains|is left|is remaining))"
    ),
    "increased_final": (
        rf"(?:{WHAT} (?:(?:is|was) (?:there )?now|(?:is|was) there (?:afterward|afterwards))|"
        rf"{ACTION} (?:the )?(?:(?:new|final|increased|resulting|updated) (?:amount|volume|quantity|"
        r"balance|total|weight|value|price|stock)|total after (?:the )?increase))"
    ),
}
REQUEST = {op: re.compile(pattern, re.I | re.ASCII) for op, pattern in QUESTION.items()}
SUFFIX = re.compile(r"(?:[,;.]?\s+(?:and |then )?(?:explain (?:how you (?:got|calculated) it|the calculation|your reasoning)|"
                    r"show (?:your |the )?(?:work|calculation|steps)|justify (?:your |the )?(?:arithmetic|answer)))$", re.I)
# Match the entire description and question. The directional change determines which final quantity is compatible.
FORWARD = re.compile(rf"(?:{INITIAL}|(?:starting|start|begin|beginning) (?:with|at) |(?:an? )?(?:base|original|initial|starting) (?:quantity|amount|volume|price|value) of |){BASE}(?: of (?:water|oil|fuel|flour|milk))?"
                     rf"{JOIN}{CHANGE}{SEP}(?P<question>.+)", re.I | re.ASCII)
PASSIVE = re.compile(rf"{INITIAL}{BASE}(?: of (?:water|oil|fuel|flour|milk))?{JOIN}{RATE} "
                     rf"(?:of (?:it|its (?:contents|stock)) )?(?:(?P<loss>(?:was |is |were )?(?:lost|removed|spilled|drained)|leaked out)|"
                     rf"(?P<gain>(?:was |is |were )?added)){SEP}(?P<question>.+)", re.I | re.ASCII)
SUBORDINATE = re.compile(rf"{INITIAL}{BASE}(?: of (?:water|oil|fuel|flour|milk))?{SEP}after "
                         rf"(?:(?P<loss>losing|a loss of)|(?P<gain>gaining|an increase of)) {RATE}"
                         rf"(?: of (?:it|its contents))?{SEP}(?P<question>.+)", re.I | re.ASCII)
AFTER = re.compile(rf"after (?:a |an )?{RATE} (?:(?P<loss>loss|decrease|reduction)|(?P<gain>gain|rise|increase|growth)) "
                   rf"(?:from|on|of) (?:an? (?:initial|original|starting) (?:amount|volume|value) of )?"
                   rf"{BASE}{SEP}(?P<question>.+)", re.I | re.ASCII)
DIRECT = re.compile(rf"(?P<question>.+?) after (?:a |an )?{RATE} "
                    rf"(?:(?P<loss>loss|decrease|reduction)|(?P<gain>gain|rise|increase|growth)) "
                    rf"(?:from|on|of) {BASE}", re.I | re.ASCII)
TYPES = {"percent_to_fraction": ("percent rate", "dimensionless fraction"),
         "multiply_base": ("base quantity and fraction", "quantity change"),
         "subtract_change": ("base and quantity change", "remaining quantity"),
         "add_change": ("base and quantity change", "increased quantity"),
         "render_quantity_work": ("quantity and arithmetic expression", "text")}


def bind(prompt):
    text = " ".join(prompt.casefold().split()).rstrip(" .?!")
    text = SUFFIX.sub("", text).rstrip(" ,;.!?")
    for pattern in (FORWARD, PASSIVE, SUBORDINATE, AFTER, DIRECT):
        context = pattern.fullmatch(text)
        if context:
            break
    else:
        return None
    if Decimal(context["rate"]) > 100:
        return None
    unit = UNITS[context["unit"]]
    query = context["question"].replace("what’s ", "what is ").replace("what's ", "what is ")
    if (("volume" in query and unit not in ("litres", "millilitres")) or
            ("weight" in query and unit not in ("kg", "grams")) or
            ("price" in query and unit not in ("dollars", "euros"))):
        return None
    compatible = ("amount_lost", "remaining") if context["loss"] else ("increased_final",)
    for op in compatible:
        request = REQUEST[op].fullmatch(query)
        if request and (not request["ask_unit"] or UNITS[request["ask_unit"]] == unit):
            bindings = {"base": context["base"], "rate": context["rate"], "unit": unit, "operation": op}
            if unit in {"items", "boxes", "books", "tickets", "bags", "bottles", "people"}:
                if Fraction(bindings["base"]).denominator != 1 or oracle(bindings).denominator != 1:
                    return None
            return bindings
    return None


def contract(bindings):
    return {"domain": "percentage_change", "policy": "percentage-teacher-v1", "bank": BANK,
            "operation": bindings["operation"], "format": "worked_value",
            "arguments": ["base quantity", "percent rate", "unit"]}


def compose(bindings):
    adjustment = {"amount_lost": [], "remaining": ["subtract_change"], "increased_final": ["add_change"]}
    return ["percent_to_fraction", "multiply_base", *adjustment[bindings["operation"]], "render_quantity_work"]


def execute(program, bindings, observe=None):
    if list(program) != compose(bindings):
        raise ValueError("Stored operations do not match the requested quantity")
    base, rate = Fraction(bindings["base"]), Fraction(bindings["rate"])
    unit = bindings["unit"]
    value = rate
    for step in program:
        before = display(value)
        if step == "percent_to_fraction":
            value /= 100
        elif step == "multiply_base":
            before = [display(base), before]
            value *= base
            expression = f"{display(base)} × ({display(rate)}/100)"
        elif step in ("subtract_change", "add_change"):
            before = [display(base), before]
            add = step == "add_change"
            value = base + value if add else base - value
            expression = f"{display(base)} {'+' if add else '−'} ({expression})"
        else:
            amount = display(value)
            answer = f"{amount} {unit}. {expression} = {amount}."
            if observe:
                observe(step, {"input_type": TYPES[step][0], "input_value": [amount, unit, expression],
                               "output_type": "text", "output_value": answer, "source": "supplied skill"})
            return answer, value
        if observe:
            observe(step, {"input_type": TYPES[step][0], "input_value": before, "output_type": TYPES[step][1],
                           "output_value": display(value), "source": "supplied skill"})


def oracle(bindings):
    """Compute the final or lost amount independently as a single Decimal multiplier."""
    with localcontext() as ctx:
        ctx.prec = 48
        base, rate = Decimal(bindings["base"]), Decimal(bindings["rate"])
        numerator = {"amount_lost": rate, "remaining": 100-rate, "increased_final": 100+rate}[bindings["operation"]]
        return Fraction(base * numerator / 100)


def checked_teacher(answer, bindings):
    expected = oracle(bindings)
    lines = [line.strip().rstrip(".") for line in answer.strip().splitlines() if line.strip()]
    if len(lines) != 2:
        raise ValueError("Teacher did not give a unit-qualified result followed by an equation")
    result = re.fullmatch(rf"(\d+(?:\.\d+)?)\s+({UNIT})", lines[0], re.I)
    if not result or Fraction(result[1]) != expected or UNITS[result[2].casefold()] != bindings["unit"]:
        raise ValueError("Teacher result or unit differs from the independent oracle")
    equation = lines[1].replace("×", "*").replace("÷", "/").replace("−", "-")
    sides = equation.split("=")
    total = re.fullmatch(rf"\s*(\d+(?:\.\d+)?)(?:\s+({UNIT}))?\s*", sides[-1], re.I)
    if len(sides) != 2 or not total or (total[2] and UNITS[total[2].casefold()] != bindings["unit"]):
        raise ValueError("Teacher explanation is outside the arithmetic proof grammar")
    if Fraction(total[1]) != expected or arithmetic(sides[0], {}) != expected:
        raise ValueError("Incorrect equation in the teacher answer")
    # Require a conventional formula for the selected operation; numeric coincidences alone do not qualify.
    if not formula_matches(sides[0], bindings):
        raise ValueError("Teacher explanation does not show the requested percentage operation")


def formula_matches(expression, bindings):
    base = Fraction(bindings["base"])
    rate = Fraction(bindings["rate"])
    # Compare expression trees so redundant parentheses and decimal spelling are immaterial.
    def shape(node):
        if isinstance(node, ast.BinOp):
            return type(node.op).__name__, shape(node.left), shape(node.right)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return Fraction(str(node.value))
        return None
    def read(text):
        return shape(ast.parse(text.strip(), mode="eval").body)
    b, r, f = display(base), display(rate), display(rate/100)
    product = (f"{b}*({r}/100)", f"({r}/100)*{b}", f"{b}*{r}/100", f"{r}*{b}/100",
               f"{b}*{f}", f"{f}*{b}")
    op = bindings["operation"]
    if op == "amount_lost":
        templates = product
    else:
        sign = "-" if op == "remaining" else "+"
        factor = 1-rate/100 if op == "remaining" else 1+rate/100
        templates = [f"{b}{sign}({p})" for p in product]
        templates += [f"{b}*(1{sign}({r}/100))", f"{b}*(1{sign}{f})", f"{b}*{display(factor)}",
                      f"{display(factor)}*{b}", f"{b}*(100{sign}{r})/100", f"{b}*((100{sign}{r})/100)"]
    teacher = read(expression)
    return any(read(template) == teacher for template in templates)


def validate(program, bindings, teacher, observe):
    if teacher.get("route") != "inkling" or teacher.get("finish_reason") != "eos" or teacher["prompt_rows"] <= 0:
        raise ValueError("Expected a completed ordinary Inkling response")
    try:
        checked_teacher(teacher["answer"], bindings)
    except (SyntaxError, ArithmeticError) as exc:
        raise ValueError("Malformed teacher equation") from exc
    if execute(program, bindings, observe)[1] != oracle(bindings):
        raise ValueError("Candidate differs from percentage oracle")
    checks = []
    for base, rate in (("80", "25"), ("312.5", "4.8"), ("17", "0"), ("9", "100")):
        alternate = {**bindings, "base": base, "rate": rate}
        expected = oracle(alternate)
        if execute(program, alternate)[1] != expected:
            raise ValueError("Candidate failed changed-input checks")
        checks.append({"base": base, "rate": rate, "unit": bindings["unit"], "expected": display(expected)})
    return {"teacher_request_id": teacher["id"], "teacher_finish": "eos",
            "validated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "teacher_answer_sha256": hashlib.sha256(teacher["answer"].encode()).hexdigest(),
            "oracle": "exact Decimal multiplier by requested quantity", "request_check": "passed",
            "changed_inputs": checks}
