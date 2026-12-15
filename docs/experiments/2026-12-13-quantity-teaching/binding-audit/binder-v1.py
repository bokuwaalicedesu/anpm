"""Bind a whole, a measure per count unit, and the fraction taken to exact source spans."""
from dataclasses import dataclass
from fractions import Fraction
import re

from moc_count_lesson import unit_forms
from moc_task_router import MAX_REQUEST_CHARS


PART_QUANTITY_CONTRACT = {"domain": "basic_math", "operation": "count_units_in_share",
                          "policy": "grounded-part-quantity-v1"}
ROLES = ("whole", "per_unit", "share")
WORD = r"[a-z]{1,35}"
NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,9})(?:\.[0-9]{1,4})?"
NUMERAL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
DIVISOR = {"half": 2, "halves": 2, "third": 3, "quarter": 4, "fourth": 4,
           "fifth": 5, "sixth": 6, "eighth": 8, "tenth": 10}
WORD_SHARE = (r"(?:(?:a|an|" + "|".join(NUMERAL) + r")(?:\s+|-))?(?:half|halves|thirds?|quarters?|fourths?|fifths?|sixths?|eighths?|tenths?)")
SHARE = rf"(?P<number>{NUMBER}\s*(?:%|percent|per cent)|[0-9]{{1,4}}\s*/\s*[0-9]{{1,4}}|0\.[0-9]{{1,4}}|{WORD_SHARE})"
MEASURE = rf"(?P<number>{NUMBER})\s*-?\s*(?P<measure>{WORD})"
ENTITY = rf"(?P<entity>(?:{WORD} ){{0,4}}{WORD})"
DETERMINER = r"(?:(?:a|an|one|the|my|our|this|that|every|each) )?"
WHOLE = rf"{DETERMINER}(?:(?:whole|entire|full|complete) )?{ENTITY}"
HAS = r"(?:has|had|contains?|contained|provides?|supplies|supplied|holds?|held|weighs?|weighed|totals?|totaled|is|was|comes to)"
TOTAL = r"(?: in (?:all|total)| altogether| total| overall)?"
ACTION = r"(?P<action>ate|eats?|eaten|consumed?|consumes|used?|uses|took|takes?|taken|drank|drinks?|drunk|finished eating)"
PASSIVE = r"(?P<action>eaten|consumed|used|taken|drunk)"
ACTION_GROUPS = ("eat eats ate eaten finished", "drink drinks drank drunk", "use uses used", "take takes took taken", "consume consumes consumed")
ACTOR = rf"(?P<actor>{WORD})"
FLAGS = re.I | re.ASCII
CLAUSE_BREAK = re.compile(r"(?<!\d),|,(?!\d)|\.(?!\d)|[;:?!\n]+|\s+(?:and|with|if)\s+", FLAGS)
DISALLOWED = re.compile(
    r"\b(?:unless|instead|except|not|never|no|none|nobody|either|or|perhaps|maybe|"
    r"approximately|about|different|extra|additional|another|respectively|remaining|leftover|"
    r"yesterday|tomorrow|would have|at (?:least|most)|more than|less than)\b", FLAGS)
FOOD_HEAD = {"cheesecake": "cake", "cupcake": "cake", "shortcake": "cake", "poundcake": "cake"}
ALIASES = {"calories": "calorie", "g": "gram", "grams": "gram", "kg": "kilogram", "kilograms": "kilogram",
           "ml": "milliliter", "millilitres": "milliliter", "milliliters": "milliliter",
           "l": "liter", "litres": "liter", "liters": "liter", "kcal": "kilocalorie"}
PRONOUNS = {"he", "she", "they"}
GENERIC = {"it", "this", "that", "the whole", "the total"}


def _match(pattern, text):
    return re.fullmatch(pattern.replace(" ", r"\s+"), text, FLAGS)


def _fraction(literal):
    text = " ".join(literal.lower().replace(",", "").split())
    pct = re.fullmatch(r"([0-9.]+)\s*(?:%|percent|per cent)", text)
    if pct:
        return Fraction(pct[1]) / 100
    if text[0].isdigit():
        return Fraction(text.replace(" ", ""))
    words = text.replace("-", " ").split()
    noun = words[-1]
    denominator = DIVISOR.get(noun) or DIVISOR.get(noun.rstrip("s"))
    if len(words) == 1 and noun.endswith("s"):
        raise ValueError("Missing fraction numerator")
    return Fraction(NUMERAL.get(words[0], 1) if len(words) > 1 else 1, denominator)


def _normalized_entity(text):
    words = text.casefold().split()
    while words and words[0] in {"a", "an", "one", "my", "our", "the", "this", "that",
                                 "every", "each", "whole", "entire", "full", "complete", "same"}:
        words.pop(0)
    # Keep qualifying adjectives. A red cake and a blue cake cannot share a bound quantity.
    return " ".join(words)


def _referent(labels):
    names = {_normalized_entity(label) for label in labels} - {""}
    if len(names) <= 1:
        return next(iter(names), "")
    # An unmodified class noun can refer back to one established subtype. Never
    # unify two sibling products or collapse distinct qualifying adjectives.
    possible = [name for name in names if names == {name, FOOD_HEAD.get(name)}]
    return possible[0] if len(possible) == 1 else None


def _compatible_actor(observed, requested):
    if not requested or observed == requested:
        return True
    return requested in PRONOUNS and observed not in PRONOUNS | {"i", "we", "you"}


def _compatible_action(source, request):
    if not request:
        return True
    observed, requested = (term.lower().split()[0] for term in (source, request))
    if any(observed in verbs.split() and requested in verbs.split() for verbs in ACTION_GROUPS):
        return True
    # "Consume" can describe eating or drinking. Taking possession and using a
    # quantity have different meanings even when the same actor and amount appear.
    food_actions = set((ACTION_GROUPS[0] + " " + ACTION_GROUPS[1] + " " + ACTION_GROUPS[4]).split())
    return (observed in food_actions and requested in food_actions and
            (observed in ACTION_GROUPS[4].split() or requested in ACTION_GROUPS[4].split()))


@dataclass(frozen=True)
class PartQuantity:
    whole: Fraction
    per_unit: Fraction
    share: Fraction
    unit: str
    measure: str
    entity: str
    source: str
    spans: tuple

    @property
    def inputs(self):
        return {key: getattr(self, key) for key in ROLES}

    def bindings(self):
        return {"inputs": {key: str(value) for key, value in self.inputs.items()}, "count_unit": self.unit,
                "measure": self.measure, "entity": self.entity,
                "source_spans": {key: list(span) for key, span in zip(ROLES, self.spans)}}

    def changed_prompt(self, whole, per_unit, share):
        rendered = []
        for pos, value in enumerate((whole, per_unit, share)):
            value = Fraction(value)
            if pos < 2 and value.denominator != 1:
                raise ValueError("Changed measurement probes require integral source quantities.")
            literal = str(value)
            if pos == 2 and value.denominator == 1:
                literal = f"{value.numerator * 100}%"
            start, end = self.spans[pos]
            rendered.append((start, end, literal))
        result = self.source
        for start, end, literal in sorted(rendered, reverse=True):
            result = result[:start] + literal + result[end:]
        return result

    def format_answer(self, value):
        n = Fraction(value)
        return f"{n} {unit_forms(self.unit)[n != 1]}."


def _clauses(text):
    start = 0
    for separator in list(CLAUSE_BREAK.finditer(text)) + [None]:
        stop = separator.start() if separator else len(text)
        value = text[start:stop]
        leader = re.match(r"\s*(?:(?:if|and|then|so|given that)\s+)?", value, FLAGS)
        value = value[leader.end():].rstrip()
        if value:
            yield start + leader.end(), value
        if separator:
            start = separator.end()


def _question(text):
    parts = rf"(?P<count>{WORD})(?: of {ENTITY})?"
    # Identify the requested output before deciding whether an amount is a whole or per-unit amount.
    for pattern in (
        rf"how many {parts} (?:did|does|will|would|do|has|have) {ACTOR} {ACTION}",
        rf"how many {parts} (?:(?:is|was|were|would) (?:that|this|it)(?: be)?|(?:were|are) {PASSIVE})",
        rf"how many {parts} (?:does|did) (?:this|that) (?:represent|equal|amount to)",
        rf"how many {parts} (?:is|was|were) that (?:equivalent|equal) to",
        rf"(?:what is|find|calculate) the number of {parts} {PASSIVE}",
        rf"how many {parts}",
    ):
        match = _match(pattern, text)
        if match:
            return match


def _amount(text, forms):
    count = "(?:" + "|".join(forms) + ")"
    per = (
        rf"(?:each|every|one|a|per) {count}(?: of {WHOLE})? {HAS} {MEASURE}{TOTAL}",
        rf"{MEASURE} (?:in|for|per|to) (?:each |every |one |a )?{count}(?: of {WHOLE})?",
        rf"(?:there (?:are|is) |at ){MEASURE} (?:in|per|for) (?:each |a |one )?{count}(?: of {WHOLE})?",
        rf"{MEASURE} (?:a|each) {count}",
        rf"(?:each|a|one) {count} (?:accounts for|contributes) {MEASURE}",
        rf"(?:each|one) {count} {MEASURE}",
    )
    whole = (
        rf"{WHOLE} {HAS} (?:a total of )?{MEASURE}{TOTAL}",
        rf"(?:there (?:are|is|were|was) )?(?:a total of )?{MEASURE} (?:in|per) {WHOLE}{TOTAL}",
    )
    for role, patterns in (("per_unit", per), ("whole", whole)):
        for pattern in patterns:
            m = _match(pattern, text)
            if m:
                return role, m
    return None


def bind(prompt):
    if not isinstance(prompt, str) or not 0 < len(prompt) <= MAX_REQUEST_CHARS or DISALLOWED.search(prompt):
        return None
    clauses = list(_clauses(prompt))
    if len(clauses) != 4:
        return None
    questions = [(idx, query) for idx, (_, text) in enumerate(clauses) if (query := _question(text))]
    if len(questions) != 1:
        return None
    idx, q = questions[0]
    unit = q["count"].casefold()
    forms = unit_forms(unit)
    entities = [q["entity"]] if q["entity"] else []
    requested_actor = (q.groupdict().get("actor") or "").lower()
    amounts = {}
    measures = []
    for i, (offset, text) in enumerate(clauses):
        if i == idx:
            continue
        result = _amount(text, forms)
        if result:
            role, match = result
            raw_unit = match["measure"].lower()
            measures.append(ALIASES.get(raw_unit, unit_forms(raw_unit)[0]))
        else:
            match = _match(rf"{ACTOR} {ACTION} (?:exactly )?{SHARE}(?:(?: of)? {ENTITY})?", text)
            if not match:
                match = _match(rf"{SHARE} (?:of )?{ENTITY} (?:was|is) {PASSIVE}(?: by {ACTOR})?", text)
            if not match:
                return None
            actor = (match["actor"] or "").lower()
            if requested_actor and (not actor or not _compatible_actor(actor, requested_actor)):
                return None
            if not _compatible_action(match["action"], q.groupdict().get("action")):
                return None
            role = "share"
        if role in amounts:
            return None
        entity = match.groupdict().get("entity")
        if entity and entity.lower() not in GENERIC:
            if re.search(r"\b(?:and|of|for|to|than|after|before|plus|minus|but|that|who|whose)\b", entity, FLAGS):
                return None
            entities.append(entity)
        try:
            value = _fraction(match["number"])
        except (ValueError, ZeroDivisionError):
            return None
        amounts[role] = (value, (offset + match.start("number"), offset + match.end("number")))
    if set(amounts) != set(ROLES) or len(set(measures)) != 1:
        return None
    entity = _referent(entities)
    if entity is None or measures[0] in forms:
        return None
    values = [amounts[r][0] for r in ROLES]
    if values[0] <= 0 or values[1] <= 0 or not 0 <= values[2] <= 1:
        return None
    return PartQuantity(*values, unit=forms[0], measure=measures[0], entity=entity,
                        source=prompt, spans=tuple(amounts[r][1] for r in ROLES))
