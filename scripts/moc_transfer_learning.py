"""Learn the speaker's inventory direction from verified examples of a transfer.

The binder describes surface roles only. A preposition, verb or word order does
not select the arithmetic opcode. Each licensed construction gets its own graph.
"""
from dataclasses import dataclass
from hashlib import sha256
from functools import lru_cache
from pathlib import Path
import re

from moc_count_lesson import FLAGS, NUMBER, NON_DONORS, PERSON, WORD, unit_forms, value_of
from moc_teacher_graph import pack

START = re.compile(
    rf"(?:if\s+)?i\s+(?:have|had|start(?:ed)?\s+with)\s+(?P<x>{NUMBER})\s+(?P<item>{WORD})"
    rf"(?:\s+(?:and|then)\s+(?:then\s+)?(?:i\s+)?|\s*[,;.]\s*(?:and\s+)?(?:then\s+)?i\s+)"
    r"(?P<event>.+)", FLAGS)
QUESTION = re.compile(
    rf"[.,;?!]?\s*(?:how many(?:\s+(?P<asked>(?!(?:do|are|remain|i)\b){WORD}))?\s+"
    r"(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?:\s+(?:now|left|in total|altogether))?"
    r"|are left|remain)|what(?:'s| is) my (?:new |current )?(?:total|count))[?.!]*\s*$", FLAGS)
CUE = rf"(?P<cue>{WORD}(?:\s+(?:away|back|over|out))?)"
AMOUNT = rf"(?P<n>{NUMBER})(?:\s+(?:more\s+)?(?P<second>of them|of those|them|more|{WORD}))?"
# Surface forms are independent of the direction the teacher will nominate.
FORMS = (
    ("oblique", re.compile(rf"{CUE}\s+{AMOUNT}\s+(?P<link>to|from)\s+(?P<other>{WORD}(?:\s+{WORD}){{0,4}})", FLAGS)),
    ("double_object", re.compile(rf"{CUE}\s+(?P<other>{PERSON})\s+{AMOUNT}", FLAGS)),
)
BLOCKED_CUES = {"not", "never", "maybe", "possibly", "might", "could", "would", "should",
                "may", "will", "if", "owe", "promise", "plan", "intend", "wish"}
DIRECTION = {"OUT": "subtract", "IN": "add"}
SCHEMA = "speaker-and-peer-v1"
PORTABLE_ITEM = "portable-count-object-wn30-v1"


@lru_cache(maxsize=1)
def _portable_items():
    # At this size a delimiter-bounded byte lookup avoids 184 resident Python strings.
    return b"\n" + (Path(__file__).with_name("data") / "transfer-items.txt").read_bytes()


def portable_context(frame):
    if b"\n" + unit_forms(frame.item)[0].encode("ascii") + b"\n" in _portable_items():
        return dict(frame.context, unit=PORTABLE_ITEM)
    return None


@lru_cache(maxsize=1)
def _retail_premises():
    lines = Path(__file__).with_name("data").joinpath("retail-premises.txt").read_text().splitlines()
    return frozenset(word for word in lines if word and not word.startswith("#"))


def retail_premises(other):
    phrase = re.sub(r"^(?:a|an|the) ", "", other.casefold())
    terms = _retail_premises()
    if phrase in terms:
        return True
    # Repair a single omitted letter in a multiword source, with its head intact.
    # A lone unknown noun supplies no independent evidence of a retail counterparty.
    if " " not in phrase:
        return False
    prefix, head = phrase.rsplit(" ", 1)
    matches = [word for word in terms if word.endswith(" "+head) and len(word) == len(phrase)+1
               and any(word[:i]+word[i+1:] == phrase for i in range(len(prefix)+1))]
    return len(matches) == 1


@dataclass(frozen=True)
class TransferFrame:
    text: str
    base: int
    amount: int
    item: str
    cue: str
    other: str
    link: str
    form: str
    premises: bool = False

    @property
    def context(self):
        return {**({"counterparty_kind": "retail_premises"} if self.premises else {}),
                "domain": "inventory_count", "frame": SCHEMA, "operation": "learned_direction",
                "action": self.cue, "construction": self.form, "link": self.link, "unit": self.item}

    @property
    def bindings(self):
        return {"initial": self.base, "change": self.amount, "unit": self.item, "actor": "speaker",
                "counterparty": self.other, "cue": self.cue, "construction": self.form,
                "connector": self.link, "requested_result": "speaker's current holding"}

    @property
    def inputs(self):
        return self.base, self.amount

    # The binary graph execution ABI is shared with count induction.
    @property
    def unit(self):
        return self.item

    explicit = ""

    def event(self, amount, other, item=None):
        item = form_of(item or self.item, amount)
        if self.form == "double_object":
            return f"I {self.cue} {other} {amount} {item}"
        return f"I {self.cue} {amount} {item} {self.link} {other}"


def form_of(item, count):
    singular, plural = unit_forms(item)
    return singular if count == 1 else plural


def bind(prompt):
    if not isinstance(prompt, str) or not 0 < len(prompt) <= 1024:
        return None
    text = " ".join(prompt.split())
    start = START.fullmatch(text)
    if not start:
        return None
    item = unit_forms(start["item"].lower())[1]
    tail = start["event"]
    goal = QUESTION.search(tail)
    if goal:
        asked = goal["asked"]
        if asked and asked.lower() not in unit_forms(item):
            return None
        tail = tail[:goal.start()].strip()
    else:
        # A question mark with an unbound target must never become a declaration.
        if "?" in tail or text.casefold().startswith("if "):
            return None
        tail = tail[:-1].strip() if tail.endswith(".") else tail
    for form, syntax in FORMS:
        match = syntax.fullmatch(tail)
        if not match:
            continue
        cue, other = match["cue"].lower(), match["other"]
        premises = False
        if not re.fullmatch(PERSON, other, FLAGS):
            premises = form == "oblique" and retail_premises(other)
            if not premises:
                continue
        second = (match["second"] or "").lower()
        if (second not in ("", "of them", "of those", "them", "more", *unit_forms(item))
                or other.lower() in NON_DONORS or cue.split()[0] in BLOCKED_CUES):
            return None
        return TransferFrame(text, int(start["x"]), int(match["n"]), item, cue, other,
                             (match.groupdict().get("link") or "").lower(), form, premises)
    return None


def _result(frame, record, context):
    value = value_of(record, frame)
    if value < 0:
        raise ValueError("The witnessed transfer would make the current holding negative.")
    operation = record["graph"]["nodes"][-1]["op"]
    return dict(answer=f"{value} {form_of(frame.item, value)} now.", value=value,
                unit=frame.item, owner="speaker", operation=operation, verified=True,
                direction="outgoing" if operation == "subtract" else "incoming",
                contract=context, program=record["program"])


def serve(store, frame):
    # Exact records remain usable, including checkpoints predating typed promotion.
    for context in (frame.context, portable_context(frame)):
        if context is not None:
            record = store.lookup_execution(context)
            if record:
                return _result(frame, record, context)
    return None


def _observation(native, kind):
    if not isinstance(native, dict) or native.get("route") not in {"inkling", "teacher"}:
        raise ValueError("Expected an identifiable teacher response.")
    from moc_connected_teacher import valid_meter
    provider = native.get("teacher_provider") or native.get("provider") or native["route"]
    model = native.get("teacher_model", native.get("model", provider))
    adapter = native.get("teacher_adapter", native["route"])
    stop = native.get("provider_finish_reason", native.get("finish_reason"))
    if (any(not isinstance(k, str) or not k.strip() for k in (provider, model, adapter, native.get("id")))
            or native.get("finish_reason") not in ("eos", "stop") or stop not in ("eos", "stop")
            or not isinstance(native.get("answer"), str) or not native["answer"].strip()
            or not valid_meter(native)):
        raise ValueError("A completed teacher receipt requires an ID, model, adapter and measured positions.")
    return dict(kind=kind, provider=provider, model=model, adapter=adapter, finish_reason=stop,
                request_id=native["id"], prompt_positions=native["prompt_rows"], decode_positions=native["decode_rows"],
                **{k:native[k] for k in ("teacher_identity","usage") if k in native},
                answer_sha256=sha256(native["answer"].encode()).hexdigest())


def _visible_value(answer, frame):
    """Full claim grammar, optionally accompanied by an independently graded arithmetic witness."""
    from moc_count_lesson import parse_count_claim
    text = answer.replace("**","").replace("−","-").strip()
    try:
        return parse_count_claim(text, frame)
    except ValueError:
        pass
    item = "(?:" + "|".join(re.escape(word) for word in set(unit_forms(frame.item))) + ")"
    bare = re.fullmatch(rf"(-?\d+)(?:\s+{item})?[.!]?", text, FLAGS)
    if bare:
        return int(bare[1])
    # Common teacher rendering: arithmetic first, then a matching holder statement.
    eq = re.fullmatch(rf"(?:you (?:now )?have\s+)?(?P<a>\d+)(?:\s+{item})?\s*(?P<op>[+-])\s*"
                      rf"(?P<b>\d+)(?:\s+{item})?\s*=\s*(?P<value>-?\d+)(?:\s+{item})?"
                      rf"(?:\s+(?:left|remaining|now))?[.!]?", text, FLAGS)
    if eq:
        a, b, value = int(eq["a"]), int(eq["b"]), int(eq["value"])
        if (a,b) == frame.inputs and value == (a+b if eq["op"]=="+" else a-b):
            return value
    raise ValueError("The teacher's visible answer was not an unambiguous holding for this item.")


def learn(store, frame, native, ask, stage=None):
    """At most five follow-ups on the supplied teacher, then a normal compact admission."""
    observations = [_observation(native, "original")]
    provider = observations[0]["provider"]

    def probe(kind, question):
        response = ask(question)
        evidence = _observation(response, kind)
        identity_keys = ("model", "provider", "adapter", "teacher_identity")
        if (any(evidence.get(key) != observations[0].get(key) for key in identity_keys)
                or any(r["request_id"] == evidence["request_id"] for r in observations)):
            raise ValueError("The experiment needs independent observations from the same teacher.")
        evidence["prompt"] = question
        observations.append(evidence)
        if stage:
            stage("transfer_probe", "Check teacher transfer semantics", "executed",
                  {**evidence, "output":response["answer"]})
        return response["answer"].strip()

    value = None
    try:
        value = _visible_value(native["answer"], frame)
    except ValueError:
        if not re.fullmatch(r"(?:ok(?:ay)?|understood|got it|noted|sure|all right)[.!]?", native["answer"].strip(), FLAGS):
            raise
    if value is None:
        answer = probe("clarify_result", frame.text+" What is my current holding? Reply only with its integer value.")
        value = _visible_value(answer, frame)

    observations[-1].update(inputs=list(frame.inputs), value=value)
    label = probe("semantic_direction",
        "Classify the completed inventory event described by the speaker. Reply only OUT if goods leave "
        "the speaker's own holding, IN if goods enter it, or OTHER if no definite transfer of the goods "
        "has occurred. A promise, offer, debt, or display is OTHER. The labels refer to the speaker. "
        "Event: " + frame.text)
    direction = re.fullmatch(r"(OUT|IN|OTHER)[.!]?", label.strip("* \"'"), FLAGS)
    if not direction or direction[1].upper() not in DIRECTION:
        raise ValueError("The teacher did not nominate a definite change to the speaker's holding.")
    operation = DIRECTION[direction[1].upper()]
    def holding(x, n):
        return x+n if operation=="add" else x-n
    if value != holding(frame.base, frame.amount) or value < 0:
        raise ValueError("The original holding disagrees with the teacher's nominated direction.")
    observations[-1]["label"] = direction[1].upper()

    x,n = next(pair for pair in ((31, 7),(43, 9)) if pair != frame.inputs)
    # All interventions preserve the role type on the source contract.
    site = "the store" if frame.other.casefold() != "the store" else "the shop"
    other = site if frame.premises else ("Maya" if frame.other.casefold() != "maya" else "Noah")
    changed = f"I have {x} {frame.item} and {frame.event(n, other)[2:]}. How many {frame.item} do I have now?"
    changed_frame = bind(changed)
    if not changed_frame or changed_frame.context != frame.context:
        raise ValueError("Changing the amounts or counterparty changed the bound transfer.")
    answer = probe("changed_amounts", changed+" Respond with just the integer.")
    if _visible_value(answer, changed_frame) != holding(x,n):
        raise ValueError("The teacher's changed-count observation contradicts the candidate graph.")
    observations[-1].update(inputs=[x,n], value=holding(x,n))

    x,n,y = 47,11,23
    other = site if frame.premises else ("Lena" if frame.other.casefold() != "lena" else "Noah")
    question = (f"I have {x} {frame.item}. {other} has {y} {frame.item}. {frame.event(n, other)}. "
                f"After this one event how many {frame.item} do I have, and how many does {other} have? "
                "Return just two integers separated by a comma, in that order.")
    answer = probe("two_holders", question)
    pair = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*[.]?\s*", answer)
    i_hold = holding(x,n)
    if not pair or (int(pair[1]), int(pair[2])) != (i_hold, x+y-i_hold):
        raise ValueError("The teacher's speaker/peer counts did not preserve direction and quantity.")
    observations[-1].update(inputs=[x,n,y], speaker=i_hold, peer=x+y-i_hold)

    context = frame.context
    generalized = portable_context(frame)
    if generalized:
        alternate = "pencils" if frame.item != "pencils" else "toys"
        x, n = 26, 5
        changed_event = frame.event(n, site if frame.premises else "Alex", item=alternate)
        def item_question(opening_item, event):
            return f"I have {x} {opening_item} and {event[2:]}. How many {opening_item} do I have now?"
        question = item_question(alternate, changed_event)
        swapped = bind(question)
        mixed = bind(item_question(frame.item, changed_event))
        if swapped is None or portable_context(swapped) != generalized or mixed is not None:
            raise ValueError("Item substitution must preserve the type while rejecting mixed-unit transfers.")
        response = probe("changed_item", question+" Respond with just the integer.")
        try:
            result = _visible_value(response, swapped)
        except ValueError:
            result = None
        observations[-1].update(inputs=[x,n], item=alternate, value=result, mixed_items_rejected=True)
        # If the verb changes sense for the substitute, retain only the verified original item.
        if result == holding(x,n):
            context = generalized

    graph = pack((operation, ("base",), ("rate",)))
    program = [node["op"] for node in graph["nodes"]]
    receipt = {"source":"ordinary teacher, direction nomination and counterfactual transfer observations",
               "teacher_request_id":native["id"], "teacher_provider":provider,
               "teacher_model":observations[0]["model"], "teacher_adapter":observations[0]["adapter"],
               "operand_roles":["speaker opening holding","event count"],
               "validation":"speaker holding agrees with changed amounts and reciprocal peer accounting",
               "observations":observations}
    receipt["unit_scope"] = context["unit"]
    prior = store.lookup_execution(context)
    if not prior:
        store.admit(context, program, receipt, graph=graph)
    winner = serve(store, frame)
    if not winner or winner["value"] != value or winner["operation"] != operation:
        raise ValueError("Another graph for this construction disagrees with the verified observations.")
    return {**winner, "context":context,"changed":prior is None,"observations":observations}
