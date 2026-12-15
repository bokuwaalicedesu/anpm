"""Formatting instructions shared by ordinary and ANPM-backed percentage requests."""
import re

RATE_MENTION = re.compile(r"%|\bpercent(?:age)?\b|\bper cent\b", re.I)
PERCENT_POLICY = (
    " If this is a single, fully specified percentage-change question, answer in exactly two plain-text lines. "
    "Put the numerical result followed by its unit on line one. On line two give one arithmetic equation using "
    "the supplied numbers, +, -, *, / and parentheses, ending with = and the result. "
    "Use decimal numerals without markdown or commentary. If the question is ambiguous, missing inputs, "
    "or asks for something else, address that request normally."
)
