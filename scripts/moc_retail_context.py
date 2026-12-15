"""Typed membership, exception and credential readers for a single retail reduction."""

from dataclasses import dataclass, field
import fcntl
import os
import tempfile

from moc_ram import ensure_dir, fsync_dir
from pathlib import Path
import re
import struct
import zlib

import moc_offer_scope as old
from moc_public_binding import slots

# Free-text names may prove identity. For inequalities used to grant a discount we
# restrict the vocabulary to disjoint retail categories, grouping possible synonyms.
# Unknown relationships (e.g. "appliance" vs "toaster") must abstain.
_PRODUCTS = """
apron,smock; backpack,rucksack; basket; beaker; belt; blanket,throw; blender; bowl; bracelet;
brush; bucket,pail; cabinet; camera; candle; cap,hat,beanie; charger; clock; coat,jacket; colander;
curtain; cushion,pillow; desk; doll; drill; dress; duffel,duffle; easel; eraser; fan; fork;
frame; frying-pan,skillet,pan; glove,mitten; grinder; hammer; headphones,headset; iron;
jar; jug,pitcher; kettle; keyboard; knife; ladle; lamp,lantern,light; laptop,computer;
lid; marker,pen; mat,rug; mirror; mixer; monitor,screen; mug,cup; napkin; notebook,pad;
oven,range; paper; pencil; plate,dish; planter,pot; printer; radio; ruler; sander;
sandals,shoe,sneaker,boot; saucepan; scarf; shelf; shirt,blouse; skirt; soap; sock;
speaker; spatula; spoon; stapler; stool,chair; suitcase; sweater,jumper; table;
tablet; tape; teapot; thermometer; thermos,flask,bottle; toaster; towel; tray; tripod;
trousers,pants; umbrella; vase; wallet,purse; watch; whisk; wrench,spanner
"""
CATEGORIES = {
    name.strip(): i for i, names in enumerate(_PRODUCTS.split(";")) for name in names.strip().split(",")
}
STOP = set(
    """unless until except excluding aside apart besides presenting showing buying checkout
eligible included includes exempt any other both neither either without includes covers cover
require requires required available qualifying selected participating someone selected members
exclusions eligible ineligible only purchase valid everything anything however excludes subject
could might currently allegedly claimed if must while provided outside otherwise never when
under over after before than most certain and discount voucher condition regular during
who whose paying bringing carrying receiving that presenting giving only then has can all
minus plus applies storewide sale promotion storewide clearance every including""".split()
)
UNIVERSAL = r"(?:everything|all (?:items|products|merchandise|purchases)|every (?:item|product))(?: (?:in|at) (?:the|this|our) (?:shop|store))?"
SALE = r"(?:(?:the|a|an|this|that|our|its|today's) )?(?:@rate@ )?(?:discount|offer|reduction|markdown|promotion|sale|deal|rebate)"
EXCEPT = r"(?:except(?: for)?|with the (?:sole )?exception of|with the exception being|excluding|apart from|other than|but not|save for|bar|excepting)"
ACTIVE = r"(?:specifically |explicitly |also )?"
POSITIVE = r"(?:includes?|covers?|appl(?:y|ies) (?:only )?to|is (?:valid|available|good) (?:only )?(?:on|for)|is (?:only )?for|is (?:restricted|limited) to|is extended to)"
NEGATIVE = r"(?:excludes?|does not (?:cover|include|apply to|extend to)|doesn't (?:cover|include|apply to)|is (?:not (?:valid|available) (?:on|for)|unavailable (?:on|for)))"
Q = old.TARGET_PATTERNS + [
    rf"(?:what(?: is|'s)|calculate|give me|tell me) (?:the |my |its )?(?:checkout total|final amount|total|purchase cost|amount due|price at checkout)(?: (?:for|on|of) {old.ITEM})?",
    rf"how much (?:do|will|would) i (?:pay|owe) (?:at the till|at the register|in the end)(?: for {old.ITEM})?",
    rf"what (?:does|would|will) {old.ITEM} cost(?: (?:at checkout|after (?:the |this )?(?:sale|discount)))?",
    rf"what(?: is|'s) (?:the |my )?(?:checkout |sale |final )?price (?:i|we) (?:pay|owe) for {old.ITEM}",
]
KEYS = ("all", "member", "other", "unspecified")
EXCLUSIONS = ("neutral", "other", "target", "unresolved")


def stop(message):
    raise ValueError(message)


def item(text):
    name = old.noun(text.strip())
    # The terminal s in thermos belongs to the singular name.
    if name.split()[-1] == "thermo" and text.strip().endswith("thermos"):
        name += "s"
    if set(name.replace("-", " ").split()) & STOP or name in {"it", "they", "them", "me", "you"}:
        stop("The item contains an unbound modifier or condition")
    return name


def item_list(text):
    text = re.sub(r"^(?:(?:only|both) )|(?: (?:only|alone))$", "", text.strip())
    return tuple(item(s) for s in re.split(r"\s*,\s*(?:and )?|\s+and\s+", text))


def known_disjoint(a, b):
    head_a, head_b = a.split()[-1], b.split()[-1]
    return (
        not set(a.split()).intersection(b.split())
        and head_a in CATEGORIES
        and head_b in CATEGORIES
        and CATEGORIES[head_a] != CATEGORIES[head_b]
    )


@dataclass
class Facts:
    prices: list = field(default_factory=list)
    all_items: bool = False
    includes: list = field(default_factory=list)
    excludes: list = field(default_factory=list)
    closed: list = field(default_factory=list)
    credentials: list = field(default_factory=list)

    def names(self, text, relation):
        values = item_list(text)
        (self.excludes if relation == "excluded" else self.includes).extend(values)
        if relation == "only":
            self.closed.append(frozenset(values))


def scope(phrase, facts):
    # Treat a clause as evidence only after consuming it end to end.
    clause = re.sub(r"^(?:today's|today,? |currently,? )\s*", "", phrase)
    clause = re.sub(
        r"^(?:(?:the|our) (?:store|shop) (?:is offering|offers|advertises) )(?=@rate@ off (?:everything|all |every ))",
        "",
        clause,
    )
    if re.fullmatch(
        rf"(?:{UNIVERSAL} (?:is |are |gets? |receives? )?(?:(?:discounted|reduced|marked down) (?:by )?@rate@|(?:a |an |on sale at )?@rate@ (?:off|discount|reduction))|(?:take |save )?@rate@ (?:off|discount on) {UNIVERSAL}|@rate@ off (?:storewide|store-wide|shopwide|shop-wide)|(?:the |a )?(?:storewide|store-wide|shopwide|shop-wide) @rate@ (?:discount|sale)|{SALE} {ACTIVE}{POSITIVE} {UNIVERSAL})",
        clause,
    ):
        facts.all_items = True
        return
    if re.fullmatch(
        rf"(?:the |a |our )?(?:(?:store|shop)[- ]?wide )?(?:offer|promotion|sale|store|shop) (?:takes|gives|offers|advertises) @rate@ off {UNIVERSAL}",
        clause,
    ):
        facts.all_items = True
        return
    if re.fullmatch(
        rf"{SALE} (?:is|applies) (?:store[- ]?wide|shop[- ]?wide|across the (?:whole|entire) (?:shop|store))|(?:there is |we have )?(?:a |an )?(?:store[- ]?wide|shop[- ]?wide) @rate@ (?:sale|offer|discount|markdown)",
        clause,
    ):
        facts.all_items = True
        return
    if m := re.fullmatch(
        rf"(.+?) (?:is|are) (?:the )?(?:only |sole )?(?:exception|exclusion)(?: (?:to|from) {SALE})?",
        clause,
    ):
        facts.names(m[1], "excluded")
        return
    if m := re.fullmatch(
        rf"(.+?) (?:is|are) (?:among (?:the )?(?:products|items) (?:covered|included) (?:by|in)|covered by|included in|eligible for|subject to) {SALE}",
        clause,
    ):
        facts.names(m[1], "included")
        return
    # A universal statement can be made without repeating the rate.
    if re.fullmatch(
        rf"{UNIVERSAL} (?:is|are) (?:included|eligible)(?: (?:in|for) (?:the|this) (?:offer|sale|discount))?",
        clause,
    ):
        facts.all_items = True
        return
    if m := re.fullmatch(rf"(?:{SALE}|it) {ACTIVE}(?P<verb>{NEGATIVE}|{POSITIVE}) (?P<items>.+)", clause):
        verb, names = m["verb"], m["items"]
        if re.fullmatch(NEGATIVE, verb):
            relation = "excluded"
        else:
            relation = (
                "only"
                if "only" in clause or "limited to" in verb or "restricted to" in verb
                else "included"
            )
        facts.names(names, relation)
        return
    if m := re.fullmatch(
        r"(?:the |a |an |our )?@rate@ (?:discount|offer|promotion|reduction|markdown) (?:on|for) (.+)",
        clause,
    ):
        facts.names(m[1], "included")
        return
    if m := re.fullmatch(
        r"(?:the )?(?:sole |only )?(?:exception|exclusion)(?: (?:to|from) (?:the|this) (?:discount|offer|sale))? is (.+)",
        clause,
    ):
        facts.names(m[1], "excluded")
        return
    if m := re.fullmatch(
        r"(.+?) (?:is|are|remain|remains) (?:explicitly )?(?:excluded|exempt|excepted|not covered|not eligible|left out|ineligible|outside)(?: (?:from|under|by|for|of) (?:the|this) (?:offer|discount|sale|promotion))?",
        clause,
    ):
        facts.names(m[1], "excluded")
        return
    if m := re.fullmatch(
        r"(.+?) (?:is|are) (?:also |specifically |explicitly )?(?:included|eligible|covered)(?: (?:in|for|under|by) (?:the|this) (?:offer|discount|sale|promotion))?",
        clause,
    ):
        facts.names(m[1], "included")
        return
    for patterns, relation in [
        (old.EXCLUDED, "excluded"),
        (old.INCLUDED, "included"),
        (old.OFFER_PATTERNS, "included"),
    ]:
        if (m := old.match_rule(patterns, clause)) is not None:
            if m.get("item") is None:
                stop("No item or universe is bound to the advertised rate")
            if m["item"] in old.PRONOUN:
                # Resolve explicit anaphora after the price sentence has been identified.
                values = facts.includes if relation == "included" else facts.excludes
                values.append("@priced@")
            else:
                facts.names(m["item"], relation)
            return
    stop("Unbound retail assertion: " + phrase)


def read_offer(phrase, facts):
    # In both word orders the exception restricts the same explicit universe.
    front = re.fullmatch(rf"({UNIVERSAL})\s*,?\s+{EXCEPT} (.+?),? (is|are|receives?|gets?) (.+)", phrase)
    if front:
        scope(" ".join([front[1], front[3], front[4]]), facts)
        facts.names(front[2], "excluded")
        return
    exc = re.fullmatch(rf"(.+?)\s*,?\s+{EXCEPT}\s+(.+)", phrase)
    if exc:
        scope(exc[1].strip(" ,"), facts)
        facts.names(exc[2], "excluded")
        return
    scope(phrase, facts)


def credential_key(phrase, mention):
    # A generic coupon need not be a specifically required promotional or valid coupon.
    words = set(phrase.split())
    modifiers = tuple(
        m
        for m in ("matching", "valid", "discount", "promotional", "promo")
        if re.search(rf"\b{m}(?: (?:promotional|discount|valid|matching|promo))* {mention}\b", phrase)
    )
    if "valid" in words and phrase.endswith(" is valid") and "valid" not in modifiers:
        modifiers = ("valid",) + modifiers
    return " ".join((*modifiers, mention))


def read_credentials(phrase, facts):
    for patterns, state in [(old.REQUIRES, "requires"), (old.HELD, "held"), (old.ABSENT, "absent")]:
        if (m := old.match_rule(patterns, phrase)) is not None:
            facts.credentials.append((state, credential_key(phrase, m["credential"])))
            return True
    return False


def split_assertions(text):
    text = re.sub(
        r",?\s+(?:and|but)\s+(?=(?:i |we |it (?:is|includes|excludes)|(?:the|a|an|this) [a-z -]{1,32}? (?:is|are|costs|requires|includes|excludes)\b))",
        ". ",
        text,
    )
    text = re.sub(
        r",\s*(?=(?:how |what |i |we |(?:a|the|this) [\w -]{1,32}? (?:is|are|gets|costs|receives)\b))",
        ". ",
        text,
    )
    text = re.sub(
        r"\s+and\s+(?=(?:is |gets? |receives? |qualifies? for )(?:a |an )?(?:@rate@|discounted by @rate@))",
        ". it ",
        text,
    )
    text = re.sub(
        r"\s+with (?:a |an )?@rate@ (?:discount|reduction) (?:on|for) ", ". a @rate@ discount on ", text
    )
    return [p.strip(" ,") for p in re.split(r"[.;!]", text) if p.strip(" ,")]


def read(prompt):
    bindings, _, _ = slots(prompt)
    if bindings["unit"] not in {"dollars", "euros"} or len(prompt) > 1000 or "@" in prompt:
        stop("Requires one explicit money amount and one rate")
    text = " ".join(prompt.casefold().replace("’", "'").split())
    if text.count("?") != 1 or not text.endswith("?"):
        stop("Requires one complete price question")
    text, prices = old.MONEY.subn("@price@", text)
    text, rates = old.RATE.subn("@rate@", text)
    if (prices, rates) != (1, 1):
        stop("Price or rate span is not unique")
    parts = split_assertions(text[:-1])
    query = old.match_rule(Q, parts.pop()) if parts else None
    if query is None:
        stop("Could not bind the entire checkout question")
    facts = Facts()
    for part in parts:
        if (m := old.match_rule(old.PRICE_PATTERNS, part)) is not None:
            facts.prices.append(item(m["item"]))
            continue
        if read_credentials(part, facts):
            continue
        # Split attached conditions before reading the scope; preserve their presence.
        condition = re.fullmatch(
            rf"(.+?) (?:only )?(?:with|requires?|needs?|provided (?:i|you) (?:have|present|show)|if (?:i|we|you) (?:have|present|show|hold)) {old.TOKEN}",
            part,
        )
        if condition:
            facts.credentials.append(("requires", credential_key(condition[0], condition["credential"])))
            part = condition[1]
        if mechanism := re.match(r"(?:a |the )?(coupon|voucher) (?:takes|gives|offers|promises)", part):
            facts.credentials.append(("requires", mechanism[1]))
        read_offer(part, facts)
    if len(facts.prices) != 1:
        stop("Expected one priced item")
    priced = facts.prices[0]
    mention = query.get("item")
    target = priced if mention is None or mention in old.PRONOUN else item(mention)
    if target != priced:
        stop("The requested item does not have the supplied price")

    def resolved(values):
        return {priced if v == "@priced@" else v for v in values}

    names, omitted = resolved(facts.includes), resolved(facts.excludes)
    competing = (names | omitted) - {priced}
    if competing and (
        "@priced@" in facts.includes + facts.excludes
        or mention in old.PRONOUN
        or (mention is None and re.search(r"\b(?:it|its|this item|that item)\b", text.rsplit(".", 1)[-1]))
    ):
        stop("Multiple items could supply the referenced antecedent")
    if any(names - closed for closed in facts.closed) or (facts.closed and facts.all_items):
        stop("Named eligibility conflicts with the closed offer scope")
    if names & omitted:
        stop("Both inclusion and exclusion are asserted for an item")
    membership = (
        "all" if facts.all_items else "member" if priced in names else "other" if names else "unspecified"
    )
    if priced in omitted:
        exception = "target"
    elif not omitted:
        exception = "neutral"
    elif all(known_disjoint(priced, v) for v in omitted):
        exception = "other"
    else:
        exception = "unresolved"
    creds = set(facts.credentials)
    keys, states = {n for _, n in creds}, {s for s, _ in creds}
    if len(keys) > 1 or states and ("requires" not in states or {"held", "absent"} <= states):
        stop("Credential identity or possession facts conflict")
    status = (
        "none"
        if not keys
        else "held"
        if "held" in states
        else "absent"
        if "absent" in states
        else "unknown"
    )
    links = [
        dict(source="base_price", relation="prices", target=priced),
        dict(source="question", relation="requests_price_of", target=target),
    ]
    if facts.all_items:
        links.append(dict(source="discount_rate", relation="advertised_for", target="all merchandise"))
    for n in sorted(names):
        links.append(dict(source="discount_rate", relation="includes", target=n))
    for n in sorted(omitted):
        links.append(dict(source="discount_rate", relation="excludes", target=n))
    for state, name in sorted(creds):
        links.append(
            dict(source="discount_rate" if state == "requires" else "buyer", relation=state, target=name)
        )
    return dict(
        priced_item=priced,
        offer_item="all merchandise" if facts.all_items else ", ".join(sorted(names)),
        signature=[membership, exception, status],
        relations=links,
        bindings={**bindings, "operation": "remaining"},
    )


def unpack_inherited(payload):
    head = struct.Struct("<5sH")
    if len(payload) < head.size + 4:
        stop("Truncated inherited evidence table")
    mark, count = head.unpack_from(payload)
    if (
        mark != b"AOSC\x01"
        or len(payload) != 11 + count * 34
        or struct.unpack_from("<I", payload, len(payload) - 4)[0] != zlib.crc32(payload[:-4])
    ):
        stop("Invalid inherited evidence table")
    prior = old.ScopeModel()
    for pos in range(head.size, len(payload) - 4, 34):
        if payload[pos + 1] >= len(old.LABELS):
            stop("Invalid inherited label")
        key = old.decode_key(payload[pos]), old.LABELS[payload[pos + 1]]
        prior.rules.setdefault(key, set()).add(payload[pos + 2 : pos + 34].hex())
    return prior


class RetailContextModel:
    """Store teacher-observed scope contrasts alongside the original credential evidence."""

    HEADER = struct.Struct("<5sIH")
    RECORD = struct.Struct("<BBB32s32s")

    def __init__(self, inherited=None):
        self.inherited = inherited if inherited is not None else old.ScopeModel()
        self.rules = {}

    def predict(self, prompt):
        trace = [dict(context="retail", status="entered", detail="One percentage checkout request")]
        try:
            parsed = read(prompt)
        except ValueError as exc:
            trace.append(dict(context="retail.assertions", status="defer", detail=str(exc)))
            return dict(
                serve=False,
                bindings=None,
                signature=None,
                relations=[],
                reason=str(exc),
                applies=None,
                trace=trace,
            )
        member, exc, credential = parsed["signature"]
        trace.extend(
            [
                dict(context="retail.beneficiary", status=member, detail=parsed["priced_item"]),
                dict(
                    context="retail.exception",
                    status=exc,
                    detail=[r["target"] for r in parsed["relations"] if r["relation"] == "excludes"],
                ),
                dict(
                    context="retail.credential",
                    status=credential,
                    detail=[
                        r
                        for r in parsed["relations"]
                        if r["source"] == "buyer" or r["relation"] == "requires"
                    ],
                ),
            ]
        )
        scope_labels = {label for (m, e, label) in self.rules if (m, e) == (member, exc)}
        # A positive, unqualified direct mention is the historical grounded item test.
        # Indirect eligibility (e.g. a storewide sale with another item excepted)
        # requires a qualified new teacher contrast before applying the inherited gate.
        if exc == "neutral" and member in {"member", "other"}:
            gate = "yes" if member == "member" else "no"
            source = "direct grounded item binding"
            if scope_labels and scope_labels != {gate}:
                gate = None
                source = "conflict between inherited binding and scope evidence"
        else:
            gate = next(iter(scope_labels)) if len(scope_labels) == 1 else None
            source = "matched Inkling scope contrasts" if gate else "no agreed scope contrast"
        trace.append(dict(context="retail.applicability", status=gate or "unverified", detail=source))
        label = None
        if gate == "yes":
            labels = {
                label
                for (sig, label) in self.inherited.rules
                if sig == ("same_item", "neutral", credential)
            }
            label = next(iter(labels)) if len(labels) == 1 else None
            reason = {
                "yes": "Observed scope and credential checks admit the remaining-price pathway",
                "no": "The buyer lacks the required credential",
                "unknown": "Possession of the required credential is unknown",
            }.get(label, "Missing inherited credential evidence")
            trace.append(
                dict(
                    context="retail.credential-evidence", status=label or "unverified", detail=credential
                )
            )
        elif gate == "no":
            label = "no"
            reason = "Observed relationships do not grant this item the discount"
        else:
            reason = "No independently supported scope contrast for this membership and exception"
        return {
            **parsed,
            "serve": label == "yes",
            "applies": label,
            "reason": reason,
            "bindings": parsed["bindings"] if label == "yes" else None,
            "trace": trace,
        }

    def pack(self):
        inherited = self.inherited.pack()
        records = [
            self.RECORD.pack(
                KEYS.index(m),
                EXCLUSIONS.index(e),
                old.LABELS.index(label),
                bytes.fromhex(case),
                bytes.fromhex(counter),
            )
            for (m, e, label), pairs in sorted(self.rules.items())
            for case, counter in sorted(pairs)
        ]
        data = self.HEADER.pack(b"ARSC\x01", len(inherited), len(records)) + inherited + b"".join(records)
        return data + struct.pack("<I", zlib.crc32(data))

    @classmethod
    def load(cls, path):
        payload = Path(path).read_bytes()
        if len(payload) < cls.HEADER.size + 4:
            stop("Truncated retail checkpoint")
        mark, size, n = cls.HEADER.unpack_from(payload)
        pos = cls.HEADER.size
        if (
            mark != b"ARSC\x01"
            or len(payload) != pos + size + n * cls.RECORD.size + 4
            or zlib.crc32(payload[:-4]) != struct.unpack_from("<I", payload, len(payload) - 4)[0]
        ):
            stop("Invalid retail checkpoint")
        model = cls(unpack_inherited(payload[pos : pos + size]))
        for m, e, label, src, counter in cls.RECORD.iter_unpack(payload[pos + size : -4]):
            if m >= len(KEYS) or e >= len(EXCLUSIONS) or label >= len(old.LABELS):
                stop("Invalid retail relation index")
            key = (KEYS[m], EXCLUSIONS[e], old.LABELS[label])
            model.rules.setdefault(key, set()).add((src.hex(), counter.hex()))
        return model

    def dump(self, path):
        path = Path(path)
        ensure_dir(path.parent)
        with (path.parent / (path.name + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                existing = self.load(path)
                for key, sources in existing.inherited.rules.items():
                    self.inherited.rules.setdefault(key, set()).update(sources)
                for key, pairs in existing.rules.items():
                    self.rules.setdefault(key, set()).update(pairs)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                tmp_path = Path(temp.name)
                try:
                    temp.write(self.pack())
                    temp.flush()
                    os.fsync(temp.fileno())
                    os.replace(tmp_path, path)
                    fsync_dir(path.parent)
                finally:
                    tmp_path.unlink(missing_ok=True)
