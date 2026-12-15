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
WHOLE = ENTITY
HAS = r"(?P<predicate>has|had|contains?|contained|provides?|supplies|supplied|holds?|held|weighs?|weighed|totals?|totaled|is|was|comes to)"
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
# Prefix capitalization changes quantities (e.g. mg and Mg). Unknown measurement
# spellings can match each other literally, but are never case-folded or stemmed.
SYMBOLS = {"g": "gram", "mg": "milligram", "kg": "kilogram", "m": "meter", "cm": "centimeter",
           "mm": "millimeter", "km": "kilometer", "l": "liter", "L": "liter", "ml": "milliliter",
           "mL": "milliliter", "kcal": "kilocalorie"}
MEASURES = {form: unit for unit, forms in {
    "calorie": ("calorie", "calories"), "kilocalorie": ("kilocalorie", "kilocalories"),
    "gram": ("gram", "grams"), "milligram": ("milligram", "milligrams"), "kilogram": ("kilogram", "kilograms"),
    "liter": ("liter", "liters", "litre", "litres"),
    "milliliter": ("milliliter", "milliliters", "millilitre", "millilitres"),
    "meter": ("meter", "meters", "metre", "metres"),
    "centimeter": ("centimeter", "centimeters", "centimetre", "centimetres"),
    "millimeter": ("millimeter", "millimeters", "millimetre", "millimetres"),
    "kilometer": ("kilometer", "kilometers", "kilometre", "kilometres"),
    "dollar": ("dollar", "dollars"), "cent": ("cent", "cents")
}.items() for form in forms}
PRONOUNS = {"he", "she", "they"}
OWNERS = {"my", "our", "your", "his", "her", "their", "this", "that"}
UNSUPPORTED_ENTITY = re.compile(
    r"\b(?:and|of|for|to|than|after|before|plus|minus|but|who|whose|is|are|were|was|has|have|had|"
    r"did|does|will|would|left|ate|eaten|used|took|that is|that was|both|other|unrelated|neither)\b", FLAGS)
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
    while words and words[0] in {"a", "an", "one", "the", "every", "each", "whole", "entire",
                                 "full", "complete", "same"}:
        words.pop(0)
    owner = words.pop(0) if words and words[0] in OWNERS else ""
    while words and words[0] in {"whole", "entire", "full", "complete", "same"}:
        words.pop(0)
    return owner, " ".join(words)


def _referent(labels):
    if any(UNSUPPORTED_ENTITY.search(label) for label in labels):
        return None
    references = [_normalized_entity(label) for label in labels]
    if len({owner for owner, _ in references if owner}) > 1:
        return None
    names = {name for _, name in references if name}
    if len(names) <= 1:
        return next(iter(names), "")
    # An unmodified class noun can refer back to one established subtype.
    possible = [name for name in names if names == {name, FOOD_HEAD.get(name)}]
    return possible[0] if len(possible) == 1 else None


def _compatible_actor(observed, requested):
    if not requested or observed.lower() == requested:
        return True
    # Cross-word personal reference needs a single named antecedent in the source.
    return (requested in PRONOUNS and observed.istitle() and
            observed.lower() not in PRONOUNS | {"it", "i", "we", "you", "one", "everyone", "someone", "somebody"})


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
class ScopeRelation:
    container: str
    contents: str
    count_unit: str
    reference: str
    reference_span: tuple
    whole_span: tuple
    unit_span: tuple

    def contract(self):
        return {"domain": "quantity_reference", "operation": "resolve_selected_whole",
                "policy": "teacher-grounded-v1", "container": self.container,
                "contents": self.contents, "count_unit": self.count_unit, "reference": self.reference}

    def model_fields(self):
        return {k: getattr(self, k) for k in ("container", "contents", "count_unit", "reference")}


def _scope_relation(mentions, unit, unit_span):
    """Find a possible role alignment. Only its learned contract may authorize use."""
    if "whole" not in mentions or "share" not in mentions:
        return None
    names = {role: _normalized_entity(label) for role, (label, _) in mentions.items()}
    if len({owner for owner, _ in names.values() if owner}) > 1:
        return None
    # An indefinite or distributive mention introduces a possible new group. A
    # newly specified owner likewise cannot bind to an unowned measured whole.
    if re.match(r"(?:a|an|some|each|every|one|any)\s", mentions["share"][0], FLAGS):
        return None
    possessives = OWNERS - {"this", "that"}
    for role in ("share", "per_unit", "question"):
        if role in names and names[role][0] in possessives and names[role][0] != names["whole"][0]:
            return None
    whole = names["whole"][1]
    pair = re.fullmatch(rf"({WORD}) of ({WORD})", whole)
    if pair:
        container, contents = pair.groups()
    else:
        compound = re.fullmatch(rf"({WORD}) ({WORD})", whole)
        if not compound:
            return None
        contents, container = compound.groups()
    if any(UNSUPPORTED_ENTITY.search(term) or term in GENERIC for term in (container, contents)):
        return None
    # The counted whole must be unique. A share of one package cannot refer to
    # a measured collection of packages without an additional allocation rule.
    if container != unit_forms(container)[0]:
        return None
    contents_spelling = contents
    contents = unit_forms(contents)[0]
    if container == contents:
        return None
    ref = names["share"][1]
    if not ref or not re.fullmatch(WORD, ref):
        return None
    normalized = unit_forms(ref)[0]
    if ref == container:
        reference = "container"
    elif normalized == contents and ref == contents_spelling:
        reference = "contents"
    else:
        return None
    # A separately named object in a measurement or question changes the scope.
    for role in ("per_unit", "question"):
        if role in names and names[role][1] not in (whole, ref):
            return None
    return ScopeRelation(container, contents, unit, reference, mentions["share"][1], mentions["whole"][1], unit_span)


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
    inherited_measure: bool = False
    scope: ScopeRelation | None = None

    @property
    def inputs(self):
        return {key: getattr(self, key) for key in ROLES}

    def bindings(self):
        return {"inputs": {key: str(value) for key, value in self.inputs.items()}, "count_unit": self.unit,
                "measure": self.measure, "entity": self.entity,
                "per_unit_measure_source": "parallel whole predicate" if self.inherited_measure else "explicit",
                "source_spans": {key: list(span) for key, span in zip(ROLES, self.spans)},
                **({"scope_relation": self.scope.model_fields()} if self.scope else {})}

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
        if 0 < n < 1:
            article = "an" if self.unit[0] in "aeiou" else "a"
            return f"{n} of {article} {self.unit}."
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
        rf"how many {parts} (?:did|does|do|has|have) {ACTOR} {ACTION}",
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
        rf"(?:each|every|one|a) {count}(?: of {WHOLE})? {HAS} (?P<number>{NUMBER})",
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


def inspect_binding(prompt):
    """Return a grounded candidate. A candidate with a scope still needs a learned relation."""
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
    mentions = {}
    requested_actor = (q.groupdict().get("actor") or "").lower()
    amounts = {}
    units = {}
    predicates = {}
    for i, (offset, text) in enumerate(clauses):
        if i == idx:
            continue
        result = _amount(text, forms)
        if result:
            role, match = result
            raw_unit = match.groupdict().get("measure")
            if raw_unit:
                units[role] = SYMBOLS.get(raw_unit, MEASURES.get(raw_unit, raw_unit))
            predicates[role] = (match.groupdict().get("predicate") or "").lower()
        else:
            match = _match(rf"{ACTOR} {ACTION} (?:exactly )?{SHARE}(?:(?: of)? {ENTITY})?", text)
            if not match:
                match = _match(rf"{SHARE} (?:of )?{ENTITY} (?:was|is) {PASSIVE}(?: by {ACTOR})?", text)
            if not match:
                return None
            actor = match["actor"] or ""
            if requested_actor and (not actor or not _compatible_actor(actor, requested_actor)):
                return None
            if not _compatible_action(match["action"], q.groupdict().get("action")):
                return None
            role = "share"
        if role in amounts:
            return None
        entity = match.groupdict().get("entity")
        if entity and entity.lower() not in GENERIC:
            mentions[role] = (entity, (offset + match.start("entity"), offset + match.end("entity")))
        try:
            value = _fraction(match["number"])
        except (ValueError, ZeroDivisionError):
            return None
        amounts[role] = (value, (offset + match.start("number"), offset + match.end("number")))
    if set(amounts) != set(ROLES) or len(set(units.values())) != 1 or "whole" not in units:
        return None
    inherited = "per_unit" not in units
    if inherited and (not predicates["whole"] or predicates["whole"] != predicates["per_unit"]):
        return None
    if q["entity"]:
        if not mentions:
            return None
        mentions["question"] = (q["entity"], None)
    entity = _referent([label for label, _ in mentions.values()])
    scope = None
    if entity is None:
        unit_start = clauses[idx][0] + q.start("count")
        scope = _scope_relation(mentions, forms[0], (unit_start, unit_start + len(q["count"])))
        if scope is None:
            return None
        entity = scope.container + " of " + scope.contents
    if units["whole"] in forms:
        return None
    values = [amounts[r][0] for r in ROLES]
    if values[0] <= 0 or values[1] <= 0 or not 0 <= values[2] <= 1:
        return None
    return PartQuantity(*values, unit=forms[0], measure=units["whole"], entity=entity,
                        source=prompt, spans=tuple(amounts[r][1] for r in ROLES), inherited_measure=inherited, scope=scope)


def bind(prompt, store=None):
    """Serving requires a verified scope checkpoint whenever a referent crosses noun phrases."""
    frame = inspect_binding(prompt)
    if frame is None or frame.scope is None:
        return frame
    if store is None:
        return None
    record = store.lookup_execution(frame.scope.contract())
    return frame if record and record.get("program") == ["resolve_selected_whole"] else None
