"""Bind a single percentage change to a typed executable program (backed by C++20 libanpm_domains_core.so)."""
import ctypes as C
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
from pathlib import Path
import re

from moc_native_domains_core import lib, raise_core, take_json, to_json_bytes
from moc_percentage_policy import PERCENT_POLICY
from moc_temperature import BANK as TEMPERATURE_SOURCE, arithmetic, display

NUMBER = r"[0-9]{1,7}(?:\.[0-9]{1,4})?"
UNITS = {
    alias: canonical
    for canonical, words in {
        "litres": "litres litre liters liter l",
        "millilitres": "millilitres millilitre milliliters milliliter ml",
        "kg": "kg kilograms kilogram",
        "grams": "g grams gram",
        "metres": "m meters meter metres metre",
        "dollars": "dollars dollar usd",
        "euros": "euros euro eur",
        "units": "units unit",
        "items": "items item",
        "boxes": "boxes box",
        "books": "books book",
        "tickets": "tickets ticket",
        "bags": "bags bag",
        "bottles": "bottles bottle",
        "people": "people persons",
    }.items()
    for alias in words.split()
}
UNIT = "(?:" + "|".join(sorted(UNITS, key=len, reverse=True)) + ")"
SUFFIX = re.compile(
    r"(?:[,;.]?\s+(?:and |then )?(?:explain (?:how you (?:got|calculated) it|the calculation|your reasoning)|"
    r"show (?:your |the )?(?:work|calculation|steps)|justify (?:your |the )?(?:arithmetic|answer)))$",
    re.I,
)
PEOPLE_AND_ITEMS = {"items", "boxes", "books", "tickets", "bags", "bottles", "people"}
TYPES = {
    "percent_to_fraction": ("percent rate", "fraction"),
    "multiply_base": ("base quantity and fraction", "change amount"),
    "subtract_change": ("base quantity and change amount", "remaining quantity"),
    "add_change": ("base quantity and change amount", "final quantity"),
    "render_quantity_work": ("quantity and arithmetic expression", "text"),
}

PART_POLICY = (
    " Answer this explicit percentage-of-quantity question in two short plain-text lines. "
    "First give the result alone, with a unit only if the question supplied one. "
    "Then write one arithmetic equation showing your calculation, "
    "ending with = and the result. Write whole numbers as integers. End the equation with a newline."
)

PART_GRAMMAR = r'''root ::= number unit? "\n" expression " = " number "\n"
number ::= ("0" | [1-9] [0-9]{0,11}) ("." [0-9]{0,9} [1-9])?
unit ::= " " [a-zA-Z]{1,12}
expression ::= term (op term){1,3}
term ::= number | "(" number op number ")"
op ::= " "? [*/+-] " "?
'''

BINDER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
EXECUTION_SHA256 = "ca6f952539bf77d9922980305c416c1256027815ec4c9a0d9d6e32a959878396"
BANK = "149c39d5ac16d8af7349cbe2a3a8730c7369b055bcffffc69c9d089133979cef"


def bind_part(prompt):
    if not isinstance(prompt, str):
        return None
    out = C.c_void_p()
    rc = lib().anpm_pct_bind_part(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    return take_json(out) if rc == 1 else None


def bind(prompt):
    if not isinstance(prompt, str):
        return None
    out = C.c_void_p()
    rc = lib().anpm_pct_bind(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    return take_json(out) if rc == 1 else None


def contract(bindings):
    out = C.c_void_p()
    if lib().anpm_pct_contract(to_json_bytes(bindings), C.byref(out)) != 1:
        raise_core(ValueError)
    return take_json(out)


def compose(bindings):
    out = C.c_void_p()
    if lib().anpm_pct_compose(to_json_bytes(bindings), C.byref(out)) != 1:
        raise_core(ValueError)
    return take_json(out)


def oracle(bindings):
    with localcontext() as ctx:
        ctx.prec = 48
        base, rate = Decimal(bindings["base"]), Decimal(bindings["rate"])
        numerator = {"amount_lost": rate, "remaining": 100 - rate, "increased_final": 100 + rate}[bindings["operation"]]
        return Fraction(base * numerator / 100)


def execute(program, bindings, observe=None):
    out = C.c_void_p()
    if lib().anpm_pct_execute(to_json_bytes(list(program)), to_json_bytes(bindings), C.byref(out)) != 1:
        raise_core(ValueError)
    data = take_json(out)
    if observe:
        for step in data.get("trace", ()):
            observe(step["op"], step["details"])
    return data["answer"], Fraction(int(data["numerator"]), int(data["denominator"]))


def checked_teacher(answer, bindings):
    dummy = {"id": "check", "route": "inkling", "finish_reason": "eos", "prompt_rows": 1, "answer": answer}
    validate(compose(bindings), bindings, dummy, None)


def validate(program, bindings, teacher, observe):
    out = C.c_void_p()
    rc = lib().anpm_pct_validate(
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
