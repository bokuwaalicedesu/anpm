"""Verify clause-local scope for positive uniform quantities quoted from a lesson.

The supported meanings are a count in each named unit and an explicitly additional
count supplied once per order. Ambiguous wording defers to the ordinary teacher.
This checks the quoted roles before the independent integer-domain comparison.
"""
from functools import lru_cache
from pathlib import Path
import re


ORDER = r"(?:order|purchase|transaction|shipment|delivery|invoice)"
ORDER_SCOPE = re.compile(
    rf"\b(?:(?:per|an?|each|every|the (?:whole|entire|complete))\s+(?:(?:single|individual)\s+)?{ORDER}\b"
    rf"|{ORDER}\s+(?:as a whole|itself)\b|order[- ]wide\b)", re.I)
NONUNIT = rf"(?:{ORDER}|customer|buyer|person|month|week|day|hour|cent|dollar)s?\b"
PER_UNIT = re.compile(rf"\b(?:per|(?:inside|within|in|for)\s+(?:each|every))\s+"
                      rf"(?!(?:the\s+)?{NONUNIT})[a-z][\w-]*", re.I)
UNIT_PREDICATE = re.compile(
    r"\b(?:contains?|holds?|includes?|comprises?|consists?\s+of|consisting\s+of|"
    r"comes?\s+with|containing|holding|carries|suppl(?:y|ies)|provides?|yields?|has|have|means?|represents?|"
    r"(?:is|are)\s+(?:(?:a|an)\s+)?(?:unit|group|bundle|set|pack|container)\s+of)\b", re.I)
UNIT_SUBJECT = re.compile(rf"\b(?:each|every|one|an?)\s+(?!{NONUNIT})[a-z][\w-]*\b", re.I)
UNIT_DEFINITION = re.compile(
    r"\b(?:is|means|denotes|represents)\s+(?:(?:a|an)\s+)?"
    r"(?:unit|group|bundle|set|pack|container)\s+of\s*$", re.I)
COPULAR_HEAD = re.compile(r"\b(?:is|means|denotes|represents)\s+an?\s+([a-z]+)\s+of\s*$", re.I)


@lru_cache(maxsize=1)
def _container_heads():
    data = Path(__file__).parent / "data" / "wordnet-3-container-heads.txt"
    return frozenset(line for line in data.read_text().splitlines() if line and not line.startswith("#"))


ORDER_ADDITION = re.compile(
    r"\b(?:add|adds|added|additional|extra|extras|bonus|bonuses|plus|also|on top|as well|free)\b", re.I)
UNSUPPORTED = re.compile(
    r"\b(?:no|not|never|without|excluding|exclude[ds]?|minus|negative|deduct(?:ed|s)?|"
    r"subtract(?:ed|s)?|remov(?:e|ed|es|al)|take[sn]? away|withhold[s]?|withheld|fewer|"
    r"leav(?:e|es|ing) out|skip(?:s|ped)?|los(?:e|es|t)|with the exception of|may|might|"
    r"less|shortage|instead|unless|except(?:ion)?s?|if|depending|sometimes|occasionally|"
    r"up to|at (?:most|least)|only when|first|every other|alternat(?:e|ing)|whichever|or else)\b"
    r"|[−–+\-]\s*\d|(?<!\w)[−–+\-]\s*(?=\w)",
    re.I)
SENTENCE_END = re.compile(r"[.!?;\n]")
CLAUSE_CUT = re.compile(r"\b(?:but|whereas|while)\b|(?:\band\s+|,\s*)(?=(?:the|an?|they|it|we)\s+)", re.I)
JOIN = re.compile(r"\b(?:and|but|whereas|while|plus|with)\b|,", re.I)


def _locate(text, quote):
    if not isinstance(quote, str) or not 1 <= len(quote) <= 512:
        raise ValueError("A count role needs a short exact quotation")
    matches = list(re.finditer(r"(?<![\w-])" + re.escape(quote) + r"(?![\w-])", text))
    if len(matches) != 1 or SENTENCE_END.search(quote):
        raise ValueError("A count quotation must occur once within a single clause")
    return matches[0].span()


def _sentence(text, span):
    start, end = span
    previous = list(SENTENCE_END.finditer(text, 0, start))
    following = SENTENCE_END.search(text, end)
    return previous[-1].end() if previous else 0, following.start() if following else len(text)


def _clauses(text, unit, order):
    left, right = _sentence(text, unit)
    if order is None:
        return (left, right), None
    ahead, behind = _sentence(text, order)
    if (left, right) != (ahead, behind):
        return (left, right), (ahead, behind)
    earlier, later = sorted((unit, order))
    if earlier[1] >= later[0]:
        raise ValueError("The unit and order counts must have separate source spans")
    joins = list(JOIN.finditer(text, earlier[1], later[0]))
    if not joins:
        raise ValueError("The unit and order counts need distinguishable clauses")
    # Prefer a real clause conjunction to a comma introducing a modifier. Retain
    # 'plus' or 'with' on the right so its additive meaning stays with its count.
    mark = next((m for m in joins if m.group().lower() in ("and","but","while","whereas","plus")), joins[0])
    first, second = (left, mark.start()), (mark.start(), right)
    return (first, second) if earlier == unit else (second, first)


def validate_scope(lesson, per_unit_quote, once_per_order_quote):
    """Require literal unit and order counts to be owned by their stated source clauses via C++20 libanpm_induced.so."""
    if (not isinstance(lesson, str) or not isinstance(per_unit_quote, str)
            or not isinstance(once_per_order_quote, str)):
        raise ValueError("A count role needs a short exact quotation")
    from moc_native_induced import lib as _ind_lib, raise_induced
    rc = _ind_lib().anpm_induced_validate_scope(
        lesson.encode("utf-8"),
        per_unit_quote.encode("utf-8"),
        once_per_order_quote.encode("utf-8"),
    )
    if rc != 1:
        raise_induced(ValueError)


def _py_validate_scope(lesson, per_unit_quote, once_per_order_quote):
    if (not isinstance(lesson, str) or not 1 <= len(lesson) <= 4000
            or not isinstance(once_per_order_quote, str)):
        raise ValueError("Invalid count-source text")
    if UNSUPPORTED.search(lesson):
        raise ValueError("Signed, subtractive or conditional count scope is unsupported")
    unit = _locate(lesson, per_unit_quote)
    order = _locate(lesson, once_per_order_quote) if once_per_order_quote else None
    unit_clause, order_clause = _clauses(lesson, unit, order)
    def local(clause, quote):
        left, right = clause
        for separator in CLAUSE_CUT.finditer(lesson, left, right):
            if separator.end() <= quote[0]:
                left = separator.end()
            elif separator.start() >= quote[1]:
                return left, separator.start()
            else:
                raise ValueError("A count quotation crosses a clause boundary")
        return left, right

    unit_clause = local(unit_clause, unit)
    before = lesson[unit_clause[0]:unit[0]]
    entire = lesson[unit_clause[0]:unit_clause[1]]
    # Include the quotation in the prefix: a teacher may quote 'each tin holds five pins'.
    through = lesson[unit_clause[0]:unit[1]]
    declared = UNIT_SUBJECT.search(through)
    head = COPULAR_HEAD.search(before)
    container = (head and UNIT_SUBJECT.search(before, 0, head.start())
                 and head.group(1).lower() in _container_heads())
    if (ORDER_SCOPE.search(entire) or not (PER_UNIT.search(entire) or UNIT_DEFINITION.search(before) or container
            or (declared and UNIT_PREDICATE.search(through, declared.end()))
            or (declared and re.search(r"\b(?:is|equals)\s*$", before[declared.end():], re.I)))):
        raise ValueError("The quoted unit quantity lacks an unambiguous positive per-unit clause")
    if order_clause is not None:
        order_clause = local(order_clause, order)
        entire = lesson[order_clause[0]:order_clause[1]]
        if not ORDER_SCOPE.search(entire) or not ORDER_ADDITION.search(entire) or PER_UNIT.search(entire):
            raise ValueError("The quoted extra quantity lacks its own additive order-scoped clause")
