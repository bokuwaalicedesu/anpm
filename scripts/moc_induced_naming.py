"""Identify explicitly linguistic 'one' spans without changing operational source quantities."""

import re

from moc_induced_scope import _container_heads

WORD = r"[a-z][a-z-]*"
SENTENCE = re.compile(r"[^.;!?\n]+")
# Only full declarative naming clauses qualify. A comma introducing a second
# independent assertion never makes the rest of the sentence part of the name.
CLAUSE = re.compile(r",(?:\s+and)?\s+(?=(?:each|every|the order|an order)\b)", re.I)


def _clean_name(name):
    return isinstance(name, str) and re.fullmatch(WORD + rf"(?: {WORD}){{0,2}}", name, re.I)


def _unit_owner(source, quote, singular):
    """Locate the subject actually owning the cited quantity; reject a disconnected name."""
    start = source.find(quote)
    if start < 0 or source.find(quote, start + 1) >= 0:
        return None
    sentence = next((s for s in SENTENCE.finditer(source) if s.start() <= start < s.end()), None)
    if sentence is None:
        return None
    prefix = source[sentence.start() : start]
    # A later denominator can change the meaning to a rate per day, customer, etc.
    # Only an independently introduced next clause can end the ownership span.
    rhs = source[start : sentence.end()]
    rhs = re.split(r",|\b(?:and|plus)\b(?=\s+(?:every|each|an? |the order))", rhs, maxsplit=1, flags=re.I)[0]
    if re.search(r"\b(?:per|when|during|depending on|for (?:each|every))\b", rhs, re.I):
        return None
    # A full-match tail forces the cited quantity to be the direct complement;
    # another named owner's intervening predicate breaks the witness.
    noun = re.escape(singular)
    predicate = (
        r"contains?|holds?|includes?|carries|has|have|supplies|provides?|"
        r"yields?|consists? of|comes? with"
    )
    explicit = re.search(rf"\b(?:each|every|an?)\s+{noun}\s+(?:{predicate})\s*$", prefix, re.I)
    if explicit:
        return ""
    container = re.search(
        rf"\b(?:each|every|an?)\s+{noun}\s+(?:is|denotes|represents)\s+an?\s+"
        rf"(?:(?:sealed|small|large|standard|individual)\s+)*(?P<head>{WORD})\s+"
        rf"(?:of|containing|holding|with)\s*$",
        prefix,
        re.I,
    )
    if container:
        return container["head"].casefold()
    return None


def naming_ones(source, operational_quote, order_quote, singular, aliases):
    """Return exact source offsets only when the observed alias and physical unit agree via C++20 libanpm_induced.so."""
    if not isinstance(source, str) or not isinstance(operational_quote, str) or not isinstance(singular, str):
        return []
    import ctypes as _C
    from moc_native_induced import lib as _ind_lib, raise_induced, take_json, to_json_bytes
    req = {
        "source": source,
        "operational_quote": operational_quote,
        "order_quote": order_quote or "",
        "singular": singular,
        "aliases": list(aliases),
    }
    out = _C.c_void_p()
    rc = _ind_lib().anpm_induced_naming_ones(to_json_bytes(req), _C.byref(out))
    if rc != 1:
        raise_induced(ValueError)
    return take_json(out)


def _py_naming_ones(source, operational_quote, order_quote, singular, aliases):
    if not _clean_name(singular) or singular not in aliases or any(not _clean_name(a) for a in aliases):
        return []
    owner = _unit_owner(source, operational_quote, singular)
    if owner is None:
        return []
    plural_options = sorted({a for a in aliases if a != singular}, key=len, reverse=True)
    plural = "(?:" + "|".join(map(re.escape, plural_options)) + ")" if plural_options else r"(?!)"
    value = rf"(?P<singular>{re.escape(singular)})"
    endings = rf"(?:,?\s+(?:plural(?: form)?(?: is)?\s+)(?P<plural>{plural}))?"
    declaration = re.compile(
        rf"\s*(?P<one>one)\s+(?P<head>{WORD})\s+is\s+(?:named|called)\s+"
        rf"(?:an?\s+)?{value}{endings}\s*",
        re.I,
    )
    inflection = re.compile(
        rf"\s*(?:(?:staff|clerks|we|they|speakers)\s+)?(?:say|use|write)\s+"
        rf"{value}\s+for\s+(?P<one>one)\s+(?P<head>{WORD})\s+and\s+"
        rf"(?P<plural>{plural})\s+for\s+more\s+than\s+(?P<many>one)\s*",
        re.I,
    )
    end_words = {
        word.casefold().removesuffix("s")
        for phrase in (operational_quote, order_quote)
        if phrase
        for word in [re.findall(WORD, phrase, flags=re.I)[-1]]
    }
    receipts = []
    for sentence in SENTENCE.finditer(source):
        for branch in (declaration, inflection):
            stop = CLAUSE.search(sentence.group())
            end = stop.start() if stop else len(sentence.group())
            match = branch.fullmatch(sentence.group(), 0, end)
            if not match:
                continue
            if stop and not any(
                q and q in sentence.group()[stop.end() :] for q in (operational_quote, order_quote)
            ):
                break
            head = match["head"].casefold()
            if head.removesuffix("s") in end_words or (
                head != owner if owner else head not in _container_heads()
            ):
                break
            for key, role in (("one", "singular_alias"), ("many", "plural_alias_threshold")):
                if key not in match.groupdict() or match[key] is None:
                    continue
                a, b = (sentence.start() + i for i in match.span(key))
                receipts.append(
                    dict(
                        start=a,
                        end=b,
                        text=source[a:b],
                        role=role,
                        singular=singular,
                        plural=match["plural"],
                        carrier=head,
                        clause_start=sentence.start() + match.start(),
                        clause_end=sentence.start() + match.end(),
                        reason="Explicit unit naming with verified aliases",
                    )
                )
            break
    return receipts
