"""Bind a single percentage change to a typed executable program."""
import ast
import datetime as dt
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re

from moc_temperature import BANK as TEMPERATURE_SOURCE, arithmetic, display
from moc_percentage_policy import PERCENT_POLICY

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
# Replace exactly one quantity and one rate with role markers before interpreting word order.
# The original decimal strings and unit remain available for exact execution.
PARAMETER = re.compile(rf"(?<![\w.+-])(?P<number>{NUMBER})\s*(?:(?P<rate>%|per cent\b|percent\b)|(?P<unit>{UNIT})\b)", re.I)
BASE = "<base>"
RATE = "<rate>"
PEOPLE_AND_ITEMS = {"items", "boxes", "books", "tickets", "bags", "bottles", "people"}
DIMENSIONS = {"volume": {"litres", "millilitres"}, "weight": {"kg", "grams"},
              "mass": {"kg", "grams"}, "price": {"dollars", "euros"}}
SUBJECT = (r"(?:(?:a|an|the|our|my|its) )?(?:(?:storage|water|fuel|stock|rainwater|retail) )?"
           r"(?:tank|reservoir|container|bucket|barrel|cistern|drum|jar|tub|vat|bin|depot|shop|store|warehouse|library|"
           r"shipment|order|inventory|stock|supply|account|population|balance|price|quantity|volume|amount|fund|batch|value|weight|mass)")
INITIAL = (rf"{SUBJECT} (?:(?:initially|originally|first) )?(?:held|had|holds|has|contained|contains|"
           rf"started (?:with|at)|starts (?:with|at)|began with|begins with|containing|holding|with|was|is|weighed|weighs|cost|costs) ")
BASE_PHRASE = (rf"(?:{INITIAL}|(?:starting|start|begin|beginning) (?:with|at) |(?:an? )?(?:base|original|initial|starting) "
               rf"(?:quantity|amount|volume|price|value|weight|mass) of |){BASE}(?: of (?:water|oil|fuel|flour|milk))?")
# These modifiers introduce no new numerical participants. Unrecognized text prevents a full match.
JOIN = (r"(?:\s*[,.;]\s*|\s+)(?:(?:which|that|and) )?(?:then )?"
        r"(?:(?:during|in) (?:transit|transport|shipping|storage)\s*,?\s+)?"
        r"(?:(?:it|the amount|the quantity|the volume|its value) )?")
LOSS_VERBS = (r"lost|loses|leaked|leaks|shed|fell by|falls by|dropped by|drops by|decreased by|decreases by|"
              r"shrank by|was reduced by|is reduced by")
GAIN_VERBS = r"increased by|increases by|rose by|rises by|grew by|grows by|gained|gains|went up by"
CONTENTS = r"(?: of (?:it|(?:its |the )?(?:initial |original |starting )?(?:amount|volume|contents|stock|value)))?"
NOUN = {"loss": r"loss|decrease|reduction|drop", "gain": r"gain|rise|increase|growth"}
VERBS = {"loss": LOSS_VERBS, "gain": GAIN_VERBS}
PARTICIPLE = {"loss": r"losing", "gain": r"gaining"}
PASSIVE = {"loss": r"(?:(?:was |is |were )?(?:lost|removed|spilled|drained)|leaked out)",
           "gain": r"(?:(?:was |is |were )?added)"}


def description_pattern(direction):
    noun = rf"(?:{NOUN[direction]})"
    change_noun = rf"(?:an? )?(?:{RATE} {noun}|{noun} of {RATE})"
    verb = rf"(?:{VERBS[direction]}) {RATE}{CONTENTS}"
    passive = rf"{RATE}{CONTENTS} {PASSIVE[direction]}"
    prospective = rf"(?:before |with |undergoing ){change_noun}"
    gerund = rf"after (?:{PARTICIPLE[direction]}) {RATE}{CONTENTS}"
    first_base = rf"{BASE_PHRASE}{JOIN}(?:{verb}|{passive}|{prospective})"
    # "Holds 80 litres after a loss" describes an endpoint. A new sentence can
    # introduce the change once the initial amount has been stated separately.
    separate_event = rf"{BASE_PHRASE}\s*[.;]\s*(?:(?:after |following ){change_noun}|{gerund})"
    first_rate = rf"(?:after |following )?{change_noun} (?:from|on|of) {BASE_PHRASE}"
    return re.compile(rf"(?:{first_base}|{first_rate}|{separate_event})", re.I | re.ASCII)


DESCRIPTIONS = {direction: description_pattern(direction) for direction in ("loss", "gain")}
ACTION = r"(?:give(?: me)?|calculate|compute|find|determine|report|tell me|what (?:is|was|will be|would be))"
QUERY_START = re.compile(r"\b(?:please )?(?:how|what|give|calculate|compute|find|determine|report|tell me)\b")
WHAT = rf"(?:how much|how many(?: (?P<ask_unit>{UNIT}))?)"
QUANTITY = r"(?:amount|quantity|volume|weight|mass|value|number of units)"
QUESTION = {
    "amount_lost": (
        rf"(?:{WHAT} (?:was (?:lost|removed)|were (?:lost|removed)|is lost|leaked out|(?:did|does) (?:it|the tank) lose|has been lost)|"
        rf"{ACTION} (?:the )?(?:{QUANTITY} (?:that was |that is )?(?:lost|removed)|loss|lost {QUANTITY}))"
    ),
    "remaining": (
        rf"(?:{WHAT} (?:(?:is|are|was|were|will be|would be) (?:left|remaining)|remain(?:s|ed)?)|"
        rf"{ACTION} (?:the )?(?:remaining (?:volume|amount|quantity|stock|balance|weight|mass|value|total)|"
        rf"{QUANTITY} (?:left|remaining)|remainder)|what (?:remains|is left|is remaining))"
    ),
    "final": (rf"(?:{ACTION} (?:the )?(?:(?:new|final|resulting|updated) "
              rf"(?:amount|volume|quantity|balance|total|weight|mass|value|price|stock)))"),
    "increased_final": (
        rf"(?:{WHAT} (?:(?:is|was) (?:there )?now|(?:is|was) there (?:afterward|afterwards))|"
        rf"{ACTION} (?:the )?(?:increased {QUANTITY}|total after (?:the )?increase))"
    ),
}
REQUEST = {op: re.compile(pattern, re.I | re.ASCII) for op, pattern in QUESTION.items()}
OUTPUT_UNIT = re.compile(rf"\s+(?:expressed |measured )?in (?P<unit>{UNIT})$")
SUFFIX = re.compile(r"(?:[,;.]?\s+(?:and |then )?(?:explain (?:how you (?:got|calculated) it|the calculation|your reasoning)|"
                    r"show (?:your |the )?(?:work|calculation|steps)|justify (?:your |the )?(?:arithmetic|answer)))$", re.I)

TYPES = {"percent_to_fraction": ("percent rate", "dimensionless fraction"),
         "multiply_base": ("base quantity and fraction", "quantity change"),
         "subtract_change": ("base and quantity change", "remaining quantity"),
         "add_change": ("base and quantity change", "increased quantity"),
         "render_quantity_work": ("quantity and arithmetic expression", "text")}


# The archived bank includes the old binding grammar in its digest. Preserve
# its identity only while its arithmetic, verifier, unit schema, and dependencies
# remain byte-equivalent. A grammar edit gets its own independently auditable ID.
def revisions():
    source = Path(__file__).read_bytes()
    schema = {"UNITS": UNITS, "NUMBER": NUMBER, "TYPES": TYPES, "PERCENT_POLICY": PERCENT_POLICY,
              "TEMPERATURE_SOURCE": TEMPERATURE_SOURCE}
    numeric_source = source.split(b"\ndef contract(bindings):\n", 1)[1]
    numeric_digest = hashlib.sha256(json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
                                   + b"\n" + numeric_source).hexdigest()
    legacy = {"34df8d9634eade354cfc78ce8a299535a3ac1f3e05ba2e80165fb3ab3d8f2b71":
              "149c39d5ac16d8af7349cbe2a3a8730c7369b055bcffffc69c9d089133979cef",
              # Adds unitless presentation while preserving every previous typed calculation.
              "ca6f952539bf77d9922980305c416c1256027815ec4c9a0d9d6e32a959878396":
              "149c39d5ac16d8af7349cbe2a3a8730c7369b055bcffffc69c9d089133979cef"}
    return hashlib.sha256(source).hexdigest(), numeric_digest, legacy.get(numeric_digest, numeric_digest)


# The learned amount-of-change graph computes base × rate / 100. An explicit
# "percent of" request wants exactly this quantity, independent of a loss event.
PART_REQUEST = re.compile(
    rf"(?:please )?(?:(?:what is|how much is|calculate|compute|find) )?"
    rf"(?P<rate>{NUMBER})\s*(?:%|percent|per cent)\s+of\s+(?P<base>{NUMBER})(?:\s+(?P<unit>{UNIT}))?",
    re.I | re.ASCII,
)
PART_POLICY = (
    " Answer this explicit percentage-of-quantity question in two short plain-text lines. "
    "First give the result alone, with a unit only if the question supplied one. "
    "Then write one arithmetic equation showing your calculation, "
    "ending with = and the result. Write whole numbers as integers. End the equation with a newline."
)

# Constrain syntax only. All digits, optional unit, operators and their order
# are chosen by Inkling. Independent value, unit and polynomial checks follow.
PART_GRAMMAR = r'''root ::= number unit? "\n" expression " = " number "\n"
number ::= ("0" | [1-9] [0-9]{0,11}) ("." [0-9]{0,9} [1-9])?
unit ::= " " [a-zA-Z]{1,12}
expression ::= term (op term){1,3}
term ::= number | "(" number op number ")"
op ::= " "? [*/+-] " "?
'''



def bind_part(prompt):
    text = " ".join(prompt.casefold().replace("what’s ", "what is ").replace("what's ", "what is ").split())
    match = PART_REQUEST.fullmatch(text.rstrip(" .?!"))
    if not match:
        return None
    unit = UNITS[match["unit"]] if match["unit"] else ""
    bindings = dict(base=match["base"], rate=match["rate"], unit=unit, operation="amount_lost",
                    requested_result="percentage_amount")
    if unit in PEOPLE_AND_ITEMS and (Fraction(bindings["base"]).denominator != 1 or oracle(bindings).denominator != 1):
        return None
    return bindings


BINDER_SHA256, EXECUTION_SHA256, BANK = revisions()


def bind(prompt):
    part = bind_part(prompt)
    if part is not None:
        return part
    text = " ".join(prompt.casefold().split()).rstrip(" .?!")
    if len(text) > 4096 or "<" in text or ">" in text:
        return None
    text = SUFFIX.sub("", text).rstrip(" ,;.!?").replace("what’s ", "what is ").replace("what's ", "what is ")
    slots = {}

    def mark(match):
        role = "rate" if match["rate"] else "base"
        slots.setdefault(role, []).append(match)
        return RATE if role == "rate" else BASE

    marked = PARAMETER.sub(mark, text)
    if len(slots.get("base", ())) != 1 or len(slots.get("rate", ())) != 1:
        return None
    base, rate = slots["base"][0], slots["rate"][0]
    if Decimal(rate["number"]) > 100:
        return None
    unit = UNITS[base["unit"]]

    start = QUERY_START.search(marked)
    if not start:
        return None
    if start.start():
        description = marked[:start.start()].strip(" .,;?!")
        query = marked[start.start():]
    else:
        parts = re.split(r"\s+(after|following|if|when|given)\s+", marked, maxsplit=1)
        if len(parts) != 3:
            return None
        query, connector, clause = parts
        description = connector + " " + clause if connector in ("after", "following") else clause

    query = query.removeprefix("please ")
    direction = next((d for d, pattern in DESCRIPTIONS.items() if pattern.fullmatch(description)), None)
    if not direction:
        return None
    preferred_unit = OUTPUT_UNIT.search(query)
    if preferred_unit:
        if UNITS[preferred_unit["unit"]] != unit:
            return None
        query = query[:preferred_unit.start()]
    if any(word in query and unit not in allowed for word, allowed in DIMENSIONS.items()):
        return None
    candidates = ("amount_lost", "remaining", "final") if direction == "loss" else ("increased_final", "final")
    for operation in candidates:
        match = REQUEST[operation].fullmatch(query)
        if not match:
            continue
        asked = match.groupdict().get("ask_unit")
        if asked and UNITS[asked] != unit:
            return None
        if operation == "final":
            operation = "remaining" if direction == "loss" else "increased_final"
        result = {"base": base["number"], "rate": rate["number"], "unit": unit, "operation": operation}
        if unit in PEOPLE_AND_ITEMS and (Fraction(base["number"]).denominator != 1 or oracle(result).denominator != 1):
            return None
        return result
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
            answer = f"{amount}{(' '+unit) if unit else ''}. {expression} = {amount}."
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
    result = re.fullmatch(rf"(\d+(?:\.\d+)?)(?:\s+({UNIT}))?", lines[0], re.I)
    if (not result or Fraction(result[1]) != expected or
            (UNITS[result[2].casefold()] if result[2] else "") != bindings["unit"]):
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
