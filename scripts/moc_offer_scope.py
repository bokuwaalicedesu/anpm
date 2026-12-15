"""Learn when a retail discount applies from grounded counterfactual teacher observations."""

import fcntl
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import zlib

from moc_public_binding import slots
from moc_temperature import display
from moc_ram import ensure_dir, fsync_dir

TEACH_POLICY = """Decide whether this percentage discount actually applies to the price of the item the customer is asking to buy. Return one JSON object only, with these four string keys:
priced_item: the item being priced, copying its noun from the question.
offer_item: the item the offer covers, copying its noun from the question; if unspecified use "unknown".
applies: "yes" if the stated discount applies now, "no" if the text rules it out, "unknown" if there is insufficient information. A requirement alone does not establish that it is satisfied.
price: final amount the customer pays, as a decimal numeral without units. If the discount does not apply and the original amount is known, give its unchanged price. If the actual price cannot be determined, use "unknown". No explanations, options, or markdown."""

# This bounded reader emits typed relations. The label for a particular tuple is learned.
# Every assertion is consumed; an unrecognized condition can never silently disappear.
ITEM = r"(?P<item>(?:[a-z][a-z'-]*\s+){0,5}[a-z][a-z'-]*)"
PRICE_QUERY = r"(?:selling |sale |discounted |checkout |final |purchase |net )?price"
MONEY = re.compile(
    r"(?:[$€]\s*|(?:usd|eur)\s+)[0-9][\d,.]*\d|(?:[$€]\s*|(?:usd|eur)\s+)\d|\d(?:[\d,.]*\d)?\s*(?:dollars?|euros?|usd|eur)\b",
    re.I,
)
RATE = re.compile(r"\d(?:[\d,.]*\d)?\s*(?:%|percent\b|per cent\b)", re.I)
OFFER = r"(?:discount|reduction|markdown|rebate)"
SELLER = r"(?:the |this |a |our )?(?:shop|store|seller|retailer|merchant)"
SALE = r"(?:the |this |that |its )?(?:discount|offer|promotion|sale|deal)"
TOKEN = r"(?:(?:the|a|an|this|that|my|valid|matching|discount|promotional|promo) )*(?P<credential>voucher|coupon|code|card|membership)"
BUYER = r"(?:i|we|the (?:buyer|customer|shopper))"
NOUN_STOP = set(
    (
        "a an the and or but if only all any some each every except excluding no not price discount "
        "off on with without for of is was has costs cost dollars percent applies excluded "
        "before after previously already listed marked original regular now sale will would "
        "voucher coupon code my your his her his another different same one neither may "
        "retailer store shop customer buyer purchased this that these those"
    ).split()
)
PRONOUN = {"it", "this item", "that item", "the item", "the product", "this product", "that product"}
PRICE_PATTERNS = [
    rf"(?:the )?(?:regular |list |sticker |marked |original |usual |shelf |retail )?price (?:of|for) {ITEM} is @price@",
    rf"(?:the )?(?:price tag|sticker|label) (?:on|for) {ITEM} (?:reads|says|shows|lists) @price@",
    rf"@price@ is (?:the )?(?:list |original |regular |sticker )?price (?:of|for) {ITEM}",
    rf"(?:i am|we are|i'm|we're) (?:buying|considering) {ITEM} (?:marked|priced|listed|tagged) (?:at )?@price@",
    rf"{ITEM} (?:has|carries) (?:a |an )?(?:list|regular|retail|shelf|sticker|marked) price of @price@",
    rf"{ITEM} (?:normally |usually |regularly |originally )?(?:costs?|retails? for|sells? for|lists? for|is priced at|is listed (?:at|for)|is (?:marked|tagged)(?: at)?|has a (?:list |regular |sticker )?price of|has a price tag of|is) @price@",
    rf"{ITEM} (?:with a )?(?:list |regular )?price (?:is|of) @price@",
]
TARGET_PATTERNS = [
    rf"(?:how much (?:will|would|do|should|must|does) (?:i|we|the (?:buyer|customer|shopper)) (?:pay|owe|spend)(?: (?:at checkout|in total))?)(?: (?:for|on) {ITEM})?",
    rf"how much (?:will|would|does|should) {ITEM} cost(?: (?:me|at checkout))?",
    rf"(?:what(?: is|'s)|what (?:will|would) be|calculate|give me|find) (?:the |its )?{PRICE_QUERY}(?: (?:of|for|on) {ITEM})?",
    rf"what (?:will|would|should|do|does) (?:i|we|the (?:buyer|customer|shopper)) pay(?: for {ITEM})?",
    rf"(?:what price (?:will|would|do|should) (?:i|we) pay|how much (?:am i|are we) (?:charged|billed|paying))(?: for {ITEM})?",
    rf"(?:what|how much) (?:will|would|does) {ITEM} (?:cost|sell for)(?: (?:me|at checkout|after the discount))?",
    rf"how much (?:is|for) {ITEM}",
    rf"(?:what is|what's) (?:my|our|the) (?:checkout|final|purchase|total) (?:price|cost|amount)(?: for {ITEM})?",
    rf"(?:give|calculate|find) (?:me )?(?:the )?(?:final |discounted |sale |purchase )?(?:cost|price) (?:of|for) {ITEM}",
]
OFFER_PATTERNS = [
    rf"(?:{SELLER} (?:offers?|gives?|advertises?|applies?|takes)|(?:there is|there's|there will be)|(?:i|we) (?:get|receive)) (?:a |an )?@rate@ (?:{OFFER}|off)(?: (?:on|for|to) {ITEM})?",
    rf"(?:a |an |the )?@rate@ {OFFER} (?:is (?:available|offered|valid) (?:on|for)|applies (?:to|on)|covers|is for|is on|on|for) {ITEM}",
    rf"(?:a |the )?(?:coupon|voucher|sale|promotion|offer) (?:takes|gives|offers) @rate@ off {ITEM}",
    rf"{ITEM} (?:gets?|receives?|has|qualifies for) (?:a |an )?@rate@ {OFFER}",
    rf"{ITEM} (?:is |are )?(?:on sale (?:at|for) |on sale (?:with a )?)?@rate@ off",
    rf"{ITEM} (?:is |are )?(?:discounted|marked down|reduced) (?:by )?@rate@",
    rf"(?:take|save) @rate@ (?:off|on) {ITEM}",
    rf"(?:the |a )?(?:offer|sale|promotion|store|shop) (?:is|advertises|offers|takes|gives) @rate@ off (?:on )?{ITEM}",
    rf"(?:only )?{ITEM} (?:qualifies|qualify) for (?:the |a )?@rate@ (?:discount|offer)",
    rf"(?:the |a )?@rate@ (?:discount|offer|promotion) (?:is (?:valid|available) only (?:on|for)|is limited to|applies only to|is only for|is for|covers only) {ITEM}",
    rf"(?:a |the )?(?:store|shop|retailer|seller) discounts {ITEM} by @rate@",
    rf"(?:the )?(?:coupon|voucher|promotion|advertisement|discount) (?:gives|offers|promises) (?:a )?@rate@ (?:discount on|reduction on|reduction for|off) {ITEM}",
    rf"@rate@ (?:off|discount for|discount on) {ITEM}",
]
EXCLUDED = [
    rf"{ITEM} (?:is|are) (?:explicitly )?(?:excluded|exempt)(?: from {SALE})?",
    rf"{ITEM} (?:is|are) (?:not included|ineligible|not eligible)(?: (?:in|for) {SALE})?",
    rf"{SALE} (?:excludes|does not (?:include|cover)|does not apply to|doesn't apply to) {ITEM}",
    rf"{ITEM} (?:does not|doesn't) (?:qualify|qualify for this offer|qualify for the discount)",
    rf"{ITEM} (?:is|are) (?:on )?(?:the )?(?:exclusion|exceptions) list",
]
INCLUDED = [
    rf"{ITEM} (?:is|are) (?:explicitly )?(?:included|eligible)(?: (?:in|for) {SALE})?",
    rf"{SALE} (?:specifically |explicitly )?(?:includes|covers) {ITEM}",
]
REQUIRES = [
    rf"{TOKEN} (?:is (?:required|needed)|must be (?:used|shown|presented))",
    rf"{SALE} (?:requires?|needs?) {TOKEN}",
    rf"(?:customers|buyers|shoppers) (?:must|need to) (?:have|show|present|hold) {TOKEN}",
    rf"(?:i|we|you) (?:must|need to) (?:have|show|present|hold) {TOKEN}",
    rf"(?:only )?{TOKEN} holders (?:qualify|are eligible)",
    rf"(?:only )?(?:with|if (?:i|we|you) (?:have|show|present|hold)|for (?:shoppers|customers) with) {TOKEN}",
]
HELD = [
    rf"my {TOKEN} is (?:valid|present|available)",
    rf"{BUYER} (?:already )?(?:have|has|hold|holds|possess|possesses|present|presents|show|shows|brought) {TOKEN}",
]
ABSENT = [
    rf"{BUYER} (?:do not|does not|don't|doesn't|cannot|can't) (?:have|hold|show|present|use) {TOKEN}",
    rf"{BUYER} (?:have|has) no {TOKEN}",
    rf"{BUYER} (?:lack|lacks|forgot) {TOKEN}",
    rf"{BUYER} (?:am|are|is) (?:shopping )?without {TOKEN}",
]


def noun(text):
    name = re.sub(r"^(?:the|a|an|my|this|that|these|those|our)\s+", "", text.casefold().strip())
    words = name.split()
    if not 1 <= len(words) <= 3 or any(
        w in NOUN_STOP or not re.fullmatch(r"[a-z]+(?:-[a-z]+)*", w) for w in words
    ):
        raise ValueError("The entity mention is not a single unambiguous item")
    # Singularize regular plurals only; qualifiers are part of the entity key.
    last = words[-1]
    if last.endswith("ies") and len(last) > 4:
        words[-1] = last[:-3] + "y"
    elif last.endswith("s") and not last.endswith(("ss", "us", "is")) and len(last) > 3:
        words[-1] = last[:-1]
    return " ".join(words)


def resolve_item(text, priced):
    if text is None or text in PRONOUN:
        if not priced:
            raise ValueError("No antecedent for the item")
        return priced
    return noun(text)


def match_rule(patterns, text):
    for pattern in patterns:
        match = re.fullmatch(pattern, text)
        if match:
            return match.groupdict()
    return None


def separate_clauses(text):
    # A conjunction is split only when both complete assertions can be consumed.
    text = re.sub(r",?\s+(?:but|and)\s+(?=(?:the |a |an |that |this |i |we |it |there ))", ". ", text)
    text = re.sub(r",\s*(?=(?:the |a |an |that |this |i |we |it |there |how |what ))", ". ", text)
    text = re.sub(
        r"\s+and\s+(?=(?:is |gets? |receives? |qualifies? for )(?:a |an )?(?:@rate@|discounted by @rate@))",
        ". it ",
        text,
    )
    text = re.sub(
        r"\s+with (?:a |an )?@rate@ (?:discount|reduction) (?:on|for) ", ". a @rate@ discount on ", text
    )
    pieces = [s.strip(" ,") for s in re.split(r"[.;!]", text) if s.strip(" ,")]
    out = []
    for piece in pieces:
        m = re.fullmatch(
            r"(.*?)\s+(?:only )?(if (?:i|we|you) (?:have|present|show|hold) .+|with (?:a |the )?(?:voucher|coupon|code|card|membership))",
            piece,
        )
        if m and m[1]:
            out.extend(m.groups())
        else:
            out.append(piece)
    return out


def scene(prompt):
    import ctypes as _C
    from moc_native_retail import lib as _retail_lib, raise_retail, take_json
    out = _C.c_void_p()
    rc = _retail_lib().anpm_offer_scope_parse(prompt.encode("utf-8"), _C.byref(out))
    if rc != 1:
        raise_retail(ValueError)
    return take_json(out)


def _py_scene(prompt):
    bindings, _, _ = slots(prompt)
    if bindings["unit"] not in {"dollars", "euros"} or len(prompt) > 1000 or "@" in prompt:
        raise ValueError("The retail scope requires one price and one rate")
    text = " ".join(prompt.casefold().replace("’", "'").split())
    if text.count("?") != 1 or not text.endswith("?"):
        raise ValueError("Expected one complete price question")
    text, n = MONEY.subn("@price@", text)
    text, k = RATE.subn("@rate@", text)
    if n != 1 or k != 1:
        raise ValueError("Could not identify unique price and rate expressions")
    pieces = separate_clauses(text[:-1])
    if not pieces:
        raise ValueError("Empty request")
    # An embedded subordinate hypothesis is not an unconditional request.
    query = match_rule(TARGET_PATTERNS, pieces.pop())
    if query is None:
        raise ValueError("The entire requested price or item could not be bound")
    entities, offers, inclusions, credentials = [], [], [], []
    for piece in pieces:
        if (m := match_rule(PRICE_PATTERNS, piece)) is not None:
            entities.append(noun(m["item"]))
        elif (m := match_rule(OFFER_PATTERNS, piece)) is not None:
            offers.append(m.get("item"))
        elif (m := match_rule(EXCLUDED, piece)) is not None:
            inclusions.append(("excluded", m["item"]))
        elif (m := match_rule(INCLUDED, piece)) is not None:
            inclusions.append(("included", m["item"]))
        elif (m := match_rule(REQUIRES, piece)) is not None:
            credentials.append(("requires", m["credential"]))
        elif (m := match_rule(HELD, piece)) is not None:
            credentials.append(("held", m["credential"]))
        elif (m := match_rule(ABSENT, piece)) is not None:
            credentials.append(("absent", m["credential"]))
        else:
            raise ValueError("Unbound assertion: " + piece)
    if len(entities) != 1 or len(offers) != 1:
        raise ValueError("Expected one explicitly priced item and one discount event")
    priced = entities[0]
    target = resolve_item(query.get("item"), priced)
    if target != priced:
        raise ValueError("Question names an item whose base price was not supplied")
    if offers[0] is None:
        raise ValueError("The offer does not identify its target item")
    offer_text = offers[0]
    if offer_text.startswith(("all ", "every ")):
        offer_text = offer_text.split(" ", 1)[1]
        if offer_text in {"items", "products", "merchandise", "item", "product"}:
            raise ValueError("Unresolved universal offer scope")
    offer = resolve_item(offer_text, priced)
    inclusions = {(status, resolve_item(item, priced)) for status, item in inclusions}
    if len(inclusions) > 1 or inclusions and next(iter(inclusions))[1] != priced:
        raise ValueError("Conflicting or unrelated exception")
    inclusion = next(iter(inclusions))[0] if inclusions else "neutral"
    credentials = set(credentials)
    names = {name for _, name in credentials}
    states = {state for state, _ in credentials}
    if len(names) > 1 or states and ("requires" not in states or {"held", "absent"} <= states):
        raise ValueError("Conflicting or unbound credential")
    condition = (
        "none" if not names else "held" if "held" in states else "absent" if "absent" in states else "unknown"
    )
    links = [
        dict(source="base_price", relation="prices", target=priced),
        dict(source="discount_rate", relation="advertised_for", target=offer),
        dict(source="question", relation="requests_price_of", target=target),
    ]
    if inclusions:
        links.append(dict(source="discount_rate", relation=inclusion, target=priced))
    if names:
        credential = next(iter(names))
        links.extend(
            [
                dict(source="discount_rate", relation="requires", target=credential),
                dict(
                    source="buyer",
                    relation={"held": "possesses", "absent": "lacks", "unknown": "possession_unknown"}[
                        condition
                    ],
                    target=credential,
                ),
            ]
        )
    return dict(
        priced_item=priced,
        offer_item=offer,
        bindings={**bindings, "operation": "remaining"},
        signature=["same_item" if offer == priced else "other_item", inclusion, condition],
        relations=links,
    )


LABELS = ("yes", "no", "unknown")
AXES = (
    ("same_item", "other_item"),
    ("neutral", "included", "excluded"),
    ("none", "held", "absent", "unknown"),
)


def qualify(prompt, native, expected_applies, expected_price=None):
    if (
        native.get("route") != "inkling"
        or native.get("finish_reason") != "eos"
        or not native.get("id")
        or not native.get("prompt_rows")
        or native.get("prompt", prompt) != prompt
    ):
        raise ValueError("A completed independent native response is required")
    content = (native.get("answer") or "").strip()
    fenced = re.fullmatch(r"`{3}(?:json)?\s*(.*?)\s*`{3}", content, re.S | re.I)
    if fenced:
        content = fenced[1]
    try:
        record = json.loads(content)
        applies = record["applies"].strip().casefold()
        raw = record["price"]
    except (TypeError, ValueError, AttributeError, KeyError) as exc:
        raise ValueError("Teacher did not produce a structured scope decision") from exc
    parsed = scene(prompt)
    for key in ("priced_item", "offer_item"):
        text = record.get(key)
        if (
            not isinstance(text, str)
            or noun(text) != parsed[key]
            or text.strip().casefold() not in prompt.casefold()
        ):
            raise ValueError("Teacher " + key + " does not match its grounded source mention")
    gold = {True: "yes", False: "no", None: "unknown"}.get(expected_applies, expected_applies)
    if applies not in LABELS or applies != gold:
        raise ValueError("Teacher applicability does not match independent scene label")
    if applies == "unknown":
        if expected_price is not None or raw not in ("unknown", "Unknown", None):
            raise ValueError("Unknown applicability requires an unresolved price")
        price = None
    else:
        b = parsed["bindings"]
        base, rate = Fraction(b["base"]), Fraction(b["rate"])
        value = base * (1 - rate / 100) if applies == "yes" else base
        try:
            stated = Fraction(str(raw).strip().replace(",", ""))
            reference = Fraction(str(expected_price))
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError("Teacher or independent price is not numeric") from exc
        if value != stated or reference != value:
            raise ValueError("Teacher price disagrees with independent price or bound graph arithmetic")
        price = display(value)
    return dict(
        **parsed,
        applies=applies,
        price=price,
        teacher_id=native["id"],
        prompt_sha256=sha256(prompt.encode()).hexdigest(),
        answer_sha256=sha256(content.encode()).hexdigest(),
    )


def encode_key(signature):
    a, b, c = (axis.index(v) for axis, v in zip(AXES, signature, strict=True))
    return (a * len(AXES[1]) + b) * len(AXES[2]) + c


def decode_key(k):
    if k >= 24:
        raise ValueError("Scope state out of range")
    a, r = divmod(k, 12)
    b, c = divmod(r, 4)
    return (AXES[0][a], AXES[1][b], AXES[2][c])


class ScopeModel:
    """Counterfactual evidence votes indexed by relations. Payloads are prompt digests."""

    def __init__(self):
        self.rules = {}

    def learn_family(self, receipts):
        if not receipts:
            raise ValueError("Empty counterfactual family")
        if len({r["teacher_id"] for r in receipts}) != len(receipts):
            raise ValueError("Counterfactual observations must be separate teacher calls")
        if (
            len(
                {
                    (r["bindings"]["base"], r["bindings"]["rate"], r["bindings"]["unit"], r["priced_item"])
                    for r in receipts
                }
            )
            != 1
        ):
            raise ValueError("Counterfactuals must preserve priced item, starting amount and rate")
        if len({r["applies"] for r in receipts}) < 2 or not any(r["applies"] == "yes" for r in receipts):
            raise ValueError("No measured positive/negative contrast")
        # Every admitted signature must participate in a teacher-observed single-axis contrast.
        supported = []
        for r in receipts:
            if any(
                r["applies"] != s["applies"]
                and sum(a != b for a, b in zip(r["signature"], s["signature"], strict=True)) == 1
                for s in receipts
            ):
                supported.append(r)
        for r in supported:
            key = (tuple(r["signature"]), r["applies"])
            self.rules.setdefault(key, set()).add(r["prompt_sha256"])
        return len(supported)

    def predict(self, prompt):
        try:
            parsed = scene(prompt)
        except ValueError as exc:
            return dict(
                serve=False, bindings=None, signature=None, relations=[], applies=None, reason=str(exc)
            )
        sig = tuple(parsed["signature"])
        labels = {label for state, label in self.rules if state == sig}
        if not labels:
            label = None
            reason = "No validated teaching contrast for these relationships"
        elif len(labels) > 1:
            label = None
            reason = "Contradictory teacher evidence for these relationships"
        else:
            label = labels.pop()
            reason = {
                "yes": "Verified offer applies to the priced item under the observed conditions",
                "no": "Learned relationship indicates the discount does not apply",
                "unknown": "Learned relationship leaves applicability unresolved",
            }[label]
        serve = label == "yes"
        return {
            **parsed,
            "serve": serve,
            "applies": label,
            "reason": reason,
            "bindings": parsed["bindings"] if serve else None,
        }

    def pack(self):
        records = []
        for (sig, label), sources in sorted(self.rules.items()):
            for source in sorted(sources):
                records.append(bytes([encode_key(sig), LABELS.index(label)]) + bytes.fromhex(source))
        body = b"AOSC\x01" + struct.pack("<H", len(records)) + b"".join(records)
        return body + struct.pack("<I", zlib.crc32(body))

    def dump(self, path):
        path = Path(path)
        ensure_dir(path.parent)
        with (path.parent / (path.name + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                other = self.load(path)
                for key, sources in other.rules.items():
                    self.rules.setdefault(key, set()).update(sources)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                temp = Path(f.name)
                try:
                    f.write(self.pack())
                    f.flush()
                    os.fsync(f.fileno())
                    os.replace(temp, path)
                    fsync_dir(path.parent)
                finally:
                    temp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        payload = Path(path).read_bytes()
        if (
            len(payload) < 11
            or payload[:5] != b"AOSC\x01"
            or len(payload) != 11 + 34 * struct.unpack_from("<H", payload, 5)[0]
            or zlib.crc32(payload[:-4]) != struct.unpack_from("<I", payload, len(payload) - 4)[0]
        ):
            raise ValueError("Invalid scope checkpoint")
        model = cls()
        for pos in range(7, len(payload) - 4, 34):
            if payload[pos + 1] >= len(LABELS):
                raise ValueError("Invalid scope label")
            key = (decode_key(payload[pos]), LABELS[payload[pos + 1]])
            model.rules.setdefault(key, set()).add(payload[pos + 2 : pos + 34].hex())
        return model
