"""Ground money units and candidate product co-references in teacher-owned spans."""

from fractions import Fraction
from os.path import commonprefix
import re

# USD denomination is part of the typed source amount. A decimal with more
# than two places or a fractional cent cannot be bound by this contract.
USD = re.compile(
    r"(?<![\w.+-])(?:\$\s*\d+(?:\.\d{1,2})?(?!\d|[.,]\d)"
    r"|\d+(?:\.\d{1,2})?\s+dollars?\b|\d+\s*(?:cents?\b|¢))",
    re.I,
)


def currency(span, source=None):
    if source is not None:
        # Some teachers quote the bare numeral and omit its neighboring
        # denomination. Never silently convert a minor unit into dollars.
        matching = [
            m for m in USD.finditer(source) if m.start() <= span["start"] and span["end"] <= m.end()
        ]
        if len(matching) != 1:
            raise ValueError("No explicit monetary denomination at this occurrence.")
        match = matching[0]
        span = {**span, "text": match[0], "start": match.start(), "end": match.end()}
    text = span["text"]
    dollars = re.fullmatch(r"(\d+(?:\.\d{1,2})?)\s+dollars?", text, re.I)
    if dollars:
        return {**span, "value": dollars[1], "unit": "dollar", "unit_scale": 1}
    cents = re.fullmatch(r"(\d+)\s*(?:cents?|¢)", text, re.I)
    if cents:
        amount = int(cents[1])
        return {**span, "value": f"{amount // 100}.{amount % 100:02d}", "unit": "cent", "unit_scale": 100}
    if re.fullmatch(r"\$?\s*\d+(?:\.\d{1,2})?", text):
        return {**span, "value": text.lstrip("$").strip()}
    raise ValueError("An amount must have an exact nonnegative cent value.")


def changed_amount(span, value):
    if span.get("unit") == "dollar":
        return re.sub(r"^\d+(?:\.\d{1,2})?", str(value), span["text"])
    if span.get("unit") != "cent":
        return ("$" if span["text"].startswith("$") else "") + str(value)
    cents = 100 * Fraction(value)
    if cents.denominator != 1:
        raise ValueError("A changed minor-unit amount has fractional cents.")
    return re.sub(r"^\d+", str(int(cents)), span["text"])


def scoped_quantities(folder, obs):
    """Replace a quote detached from its count with a checked literal inventory span."""
    from moc_choice_role_forms import number_spans
    from moc_receipt_role_teacher import quoted, noun, location, sentence, call, obj, enum, keys
    from moc_router_cycle import _save

    q = obs["prompt"]
    masked = USD.sub(lambda m: " " * len(m[0]), q)
    count_spans = number_spans(masked)
    roles = (("known_quantity", "known_count_item"), ("unknown_quantity", "target_count_item"))
    owner_names = list(dict.fromkeys(s for s in obs["items"].values() if s and s.strip()))
    repaired = {
        **obs,
        "quotes": dict(obs["quotes"]),
        "items": dict(obs["items"]),
        "receipts": list(obs["receipts"]),
    }
    used = set()
    for role, item in roles:
        candidates = {}
        for i, n in enumerate(count_spans):
            if n["text"].casefold() != obs["ports"][role].casefold():
                continue
            end = sentence(q, n)["end"]
            if i + 1 < len(count_spans):
                end = min(end, count_spans[i + 1]["start"])
            area = location(q, n["end"], end)
            for phrase in owner_names:
                hit = noun(q, phrase, area)
                if not hit or hit["start"] - n["end"] > 28:
                    continue
                quote = q[n["start"] : hit["end"]]
                if quoted(q, quote) and USD.search(quote) is None:
                    candidates[quote] = (n["start"], hit["text"])
        if not candidates:
            return obs
        if role == "known_quantity":
            task = "Which inventory declaration corresponds to the product whose individual price is already stated?"
        else:
            task = "Which inventory declaration corresponds to the product whose individual price the user requests?"
        uid, reply = call(
            folder,
            "literal-inventory-" + role,
            task
            + " Select the complete original number-plus-product phrase. Choose OTHER if none is clear or two are possible.",
            q,
            obj({"declaration": enum(*sorted(candidates), "OTHER")}),
        )
        chosen = reply["declaration"]
        if chosen not in candidates:
            # Fallback from a whole-transaction vote to a concrete occurrence
            # with a named object. Preserve the first dissenting receipt.
            mention = "known_price_item" if role == "known_quantity" else "target_goal_item"
            anchor = obs["items"][mention]
            options = [
                word
                for word, (index, name) in candidates.items()
                if keys(name) == keys(anchor) or inflection(name, anchor)
            ]
            if len(options) != 1:
                return obs
            chosen = options[0]
            index, name = candidates[chosen]
            width = len(obs["ports"][role])
            marked = q[:index] + "[" + q[index : index + width] + "]" + q[index + width :]
            subid, picked = call(
                folder,
                "inventory-owner-" + role,
                "Identify the item counted by the bracketed numeral in this complete source. The other amounts can refer to "
                "different items. Select an offered literal item name only if this particular occurrence directly counts it. "
                "Select OTHER for a different or ambiguous owner.",
                marked,
                obj({"owner": enum(name, "OTHER")}),
            )
            if picked["owner"] != name:
                return obs
            repaired["receipts"].append(subid)
        index, name = candidates[chosen]
        if index in used:
            return obs
        used.add(index)
        repaired["quotes"][role] = chosen
        repaired["items"][item] = name
        repaired["receipts"].append(uid)
    _save(folder / "inventory-repair.json", dict(original=obs, revised=repaired))
    return repaired


def package_link(q, count, price_clause):
    """A price can name the contents and the unit in two separate occurrences."""
    from moc_receipt_role_teacher import noun

    parts = re.split(r"\s+of\s+", count["text"], maxsplit=1, flags=re.I)
    if len(parts) != 2 or count["start"] >= price_clause["start"] and count["end"] <= price_clause["end"]:
        return None
    unit = noun(q, parts[0], price_clause)
    contents = noun(q, parts[1], price_clause)
    if not unit or not contents:
        return None
    if not (unit["end"] <= contents["start"] or contents["end"] <= unit["start"]):
        return None
    return contents, dict(
        kind="known",
        source=count["text"],
        target=contents["text"],
        relation="container_content",
        container=unit,
    )


def inflection(src, dst):
    """An initial-letter overlap nominates a possible relation. Native evidence is still required."""
    source, target = src.casefold(), dst.casefold()
    return (
        source.isalpha()
        and target.isalpha()
        and len(commonprefix((source, target))) >= 3
        and source != target
        and abs(len(source) - len(target)) <= 4
    )


def labels(ref):
    kind = ref["kind"]
    if ref["relation"] == "unique_head":
        names = ("full-referent", "conflicting-heads", "modified-declaration")
    elif ref["relation"] == "inflection":
        names = ("singular", "plural")
    elif ref["relation"] == "container_content":
        names = ("change-container", "change-content", "container-mismatch", "content-mismatch")
    else:
        raise ValueError("Unknown purchase co-reference.")
    return tuple(kind + "-" + n for n in names)


def check_inflection(folder, ref):
    from moc_receipt_role_teacher import call, obj, STRING

    a, b = ref["source"].casefold(), ref["target"].casefold()
    checks = []
    for label, source, desired, form in zip(labels(ref), (a, b), (b, a), ("singular", "plural")):
        uid, reply = call(
            folder,
            label,
            "Give just the ordinary English "
            + form
            + " of this product noun, preserving its meaning. Return NONE if it is uncertain.",
            source,
            obj({"word": STRING}),
        )
        checks.append(
            dict(
                label=label,
                id=uid,
                expected=desired,
                actual=reply["word"].casefold().strip(),
                prompt=source,
            )
        )
    return checks


def check_package(folder, row, ref):
    """Require both content and measure to match the price independently."""
    from moc_receipt_role_teacher import call, obj, enum, STRING, location, rebuild, money

    q = row["prompt"]
    group = row["items"]["known"]
    count = group["quantity"]
    pieces = re.search(r"\s+of\s+", count["text"], re.I)
    measure = location(q, count["start"], count["start"] + pieces.start())
    goods = location(q, count["start"] + pieces.end(), count["end"])
    producer, changes = call(
        folder,
        "replacement-package",
        "Propose a DIFFERENT unit of measure which lacks a known size conversion to the package in this problem. "
        "Give its English singular and plural. Also choose a different substance that can come in such a package. "
        "Return simple nouns with no amount, explanation or purchase description.",
        q,
        obj({"unit": STRING, "units": STRING, "content": STRING}),
    )

    def valid(terms):
        words = [terms[k].strip().casefold() for k in ("unit", "units", "content")]
        return (
            all(re.fullmatch("[a-z]{2,22}", s) and s not in q.casefold() for s in words)
            and len(set(words)) == 3
        )

    if not valid(changes):
        # Copying the inventory instead of proposing a new measure is common.
        # Remove the original transaction from this independent lexical task.
        producer, changes = call(
            folder,
            "independent-package",
            "Give a spelled-out metric unit of volume, its English plural and a common liquid. "
            "Each answer must contain exactly one word. Use ordinary nouns.",
            "Provide the three nouns.",
            obj({"unit": STRING, "units": STRING, "content": STRING}),
        )
    if not valid(changes):
        raise ValueError("No independent alternative measure and product key.")
    u, us, product = (changes[k].strip() for k in ("unit", "units", "content"))
    if group["unit_price"]["text"][:1].isupper():
        product = product.capitalize()
    probes = [
        [(measure, us.lower()), (ref["container"], u.lower())],
        [(goods, product.lower()), (group["unit_price"], product)],
        [(ref["container"], u.lower())],
        [(group["unit_price"], product)],
    ]
    checks = []
    for i, (label, edits) in enumerate(zip(labels(ref), probes)):
        prompt = rebuild(q, edits)
        dissent = []
        if i < 2:
            uid, result = money(folder, label, prompt)
            expected = row["cents"]
        else:
            # Ask which physical measure or commodity the price occurrence
            # specifies. With distinct names and no conversion, that relation
            # cannot supply the quoted inventory entry's individual price.
            choices = (u, ref["container"]["text"]) if i == 2 else (product, goods["text"])
            inspect = (
                "Which singular unit is the quoted price per?"
                if i == 2
                else "Which material is the quoted price for?"
            )
            uid, field = call(
                folder,
                label,
                inspect + " Use only the actual rate statement.",
                prompt,
                obj({"rated": enum(*choices, "UNCLEAR")}),
            )
            result = field["rated"]
            expected = choices[0]
            if result != expected:
                # A whole-story answer can import the noun from the purchase
                # list even when the price clause literally states another one.
                # Remove that competing declaration for an independent open read.
                dissent.append(dict(id=uid, rated=result))
                clause = row["clauses"]["known_unit_price"]
                span, term = edits[0]
                left = span["start"] - clause["start"]
                right = span["end"] - clause["start"]
                literal = clause["text"][:left] + term + clause["text"][right:]
                uid, field = call(
                    folder,
                    label + "-local",
                    inspect + " Quote the exact single noun from this statement. No other words.",
                    literal,
                    obj({"noun": STRING}),
                )
                answer = field["noun"].strip().casefold()
                result = (
                    expected if answer == expected.casefold() and answer in literal.casefold() else answer
                )
        checks.append(
            dict(
                label=label,
                id=uid,
                prompt=prompt,
                expected=expected,
                actual=result,
                author=producer,
                role_conflict=i >= 2,
                whole_question_dissent=dissent,
            )
        )
    return checks
