"""A source-grounded check for uniform groups, optionally with a one-time count per order.

The teacher selects literal source spans. Independent local arithmetic checks the already
synthesized candidate; this verifier never builds or repairs the candidate program.
"""

from collections import Counter
import re

from moc_induced_program import evaluate
from moc_induced_scope import validate_scope

SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
VALUES = {word: i for i, word in enumerate(SMALL)}
VALUES.update({word: 10 * i for i, word in enumerate(TENS, 2)})
PATTERN = re.compile(
    r"(?<![\w.])(?:\d+(?:\.\d+)?|" + "|".join(TENS) + r")(?!\w)" + r"|\b(?:" + "|".join(SMALL) + r")\b",
    re.I,
)
SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("rule", "per_unit_quote", "once_per_order_quote")},
    "required": ["rule", "per_unit_quote", "once_per_order_quote"],
    "additionalProperties": False,
}


def _audit_request(lesson):
    return [
        {
            "role": "system",
            "content": "You are independently checking physical quantities against a source. "
            "Extract exact contiguous quotations. No worked examples or proposed program are available to you.",
        },
        {
            "role": "user",
            "content": "Source text:\n" + lesson + "\n\nIs there a uniform number of individual "
            "end items in each counted unit, with optionally a fixed number of extra items included once per order? "
            "Set rule to uniform if this describes the complete lesson, otherwise unsupported. "
            "For per_unit_quote copy the shortest EXACT phrase containing the numerical quantity and the "
            "individual items it counts. For once_per_order_quote copy a phrase with the numerical count of "
            "extra items added once to the whole order, or return an empty string if there are none. "
            "Do not convert words to digits or change spelling when quoting.",
        },
    ], SCHEMA


def _numbers(text):
    low = text.casefold()
    matches = list(PATTERN.finditer(low))
    result = []
    previous = None
    for match in matches:
        word = match.group()
        if "." in word:
            raise ValueError("Fractional source counts need another verifier")
        value = VALUES[word] if word in VALUES else int(word)
        if (
            previous is not None
            and previous.group() in TENS
            and word in SMALL[1:10]
            and low[previous.end() : match.start()] in (" ", "-")
        ):
            result[-1] += value
        else:
            result.append(value)
        previous = match
    return result


def _quantity(lesson, quote):
    if (
        not isinstance(quote, str)
        or not quote
        or quote not in lesson
        or len(quote.split()) < 2
        or not re.search(r"[A-Za-z]{2,}", quote)
    ):
        raise ValueError("An asserted source quantity lacks its literal phrase and referent")
    numbers = _numbers(quote)
    if len(numbers) != 1:
        raise ValueError("A source phrase must identify exactly one quantity")
    return numbers[0]


def check_source(lesson, audit, program, domain, *, singular=None, aliases=()):
    import ctypes as _C
    from moc_native_induced import lib as _ind_lib, raise_induced, take_json, to_json_bytes
    req = {
        "lesson": lesson,
        "audit": audit,
        "program": program.hex() if isinstance(program, (bytes, bytearray)) else program,
        "domain": list(domain),
        "singular": singular,
        "aliases": list(aliases),
    }
    out = _C.c_void_p()
    rc = _ind_lib().anpm_induced_check_source(to_json_bytes(req), _C.byref(out))
    if rc != 1:
        raise_induced(ValueError)
    return take_json(out)
