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
    if audit["rule"] != "uniform" or re.search(
        r"\b(?:unless|except|depending|sometimes|up to|at most|at least)\b", lesson, re.I
    ):
        raise ValueError("The source does not support an unconditional uniform-count relationship")
    validate_scope(lesson, audit["per_unit_quote"], audit["once_per_order_quote"])
    unit = _quantity(lesson, audit["per_unit_quote"])
    offset = 0
    used = [unit]
    if audit["once_per_order_quote"]:
        offset = _quantity(lesson, audit["once_per_order_quote"])
        used.append(offset)
    ignored = []
    if Counter(_numbers(lesson)) != Counter(used):
        from moc_induced_naming import naming_ones
        ignored = naming_ones(lesson, audit["per_unit_quote"], audit["once_per_order_quote"], singular, aliases)
        remaining = list(lesson)
        for span in ignored:
            remaining[span["start"]:span["end"]] = " " * (span["end"] - span["start"])
        if Counter(_numbers("".join(remaining))) != Counter(used):
            raise ValueError("The source audit did not account for every explicitly stated count")
    for count in range(domain[0], domain[1] + 1):
        value = evaluate(program, count)
        if value != count * unit + offset:
            raise ValueError(
                f"Source audit failed at input {count}: the inferred program gives {value}, "
                f"the quoted unit and order counts give {count * unit + offset}"
            )
    return {
        "per_unit": unit,
        "once_per_order": offset,
        "per_unit_quote": audit["per_unit_quote"],
        "once_per_order_quote": audit["once_per_order_quote"],
        "inputs_checked": domain[1] - domain[0] + 1,
        **({"naming_number_spans": ignored} if ignored else {}),
    }
