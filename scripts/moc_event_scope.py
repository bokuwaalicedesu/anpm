"""Execute an admitted relationship between two reported positions within an event."""

from base64 import b85decode, b85encode
from functools import lru_cache
import json
import re
import zlib

from moc_context_links import contract_id
from moc_ram import encode
from moc_role_projection import BLOCK, PRONOUN, PREFIX

VERSION = "event-order.v1"
SELECTOR = (VERSION, "group-by-stage", "check-ranks", "select-rank")
SCOPES = ("event", "qualifying", "final")


def key():
    return dict(domain="event_scope", policy=VERSION, operation="read_positions")


def select_key():
    return dict(domain="event_scope", policy=VERSION, operation="resolve_positions")


# Syntactic boundaries only. Wordings that assign a position or a round
# come from teacher records. Every non-separator character must be bound.
WORD_STRING = re.compile(r"[a-z0-9]+(?:[-' ][a-z0-9]+)*\Z")
ACTOR = re.compile(r"([A-Z][a-z]{1,21})[ \t]+")
CLAUSE_BREAK = re.compile(r",?\s+(?:and|while|whereas)\s+", re.I)
SENTENCE_BREAK = re.compile(r"\.\s+")
UNSAFE_SCOPE = set(
    "another other his her their any different either respective respective's".split()
)


def _clean(text):
    return " ".join(text.lower().strip().split())


def _phrase(text, limit=96):
    return (
        isinstance(text, str)
        and len(text) <= limit
        and bool(WORD_STRING.fullmatch(text))
    )


def _validate(model):
    topic = model.get("topic") if isinstance(model, dict) else None
    if not isinstance(topic, str) or len(topic) > 72 or not _phrase(_clean(topic), 72):
        raise ValueError("Invalid event topic.")
    questions, predicates, markers = (model.get(k) for k in ("q", "pred", "scopes"))
    for bank in (questions, predicates, markers):
        if (
            type(bank) is not dict
            or not 1 <= len(bank) <= 512
            or not all(_phrase(v) for v in bank)
        ):
            raise ValueError("Invalid event language.")
    if any(type(rank) is not int for rank in predicates.values()) or set(
        predicates.values()
    ) != {1, 2}:
        raise ValueError("Two distinct positions are required.")
    if any(
        type(v) is not list
        or len(v) != 2
        or type(v[0]) is not int
        or v[0] not in (1, 2)
        or v[1] not in SCOPES
        for v in questions.values()
    ):
        raise ValueError("Invalid event question.")
    if not {"qualifying", "final"} <= set(markers.values()) <= set(SCOPES):
        raise ValueError(
            "Stage markers must distinguish preliminary and final results."
        )
    joins = model.get("joins", [])
    if type(joins) is not list or any(
        not isinstance(q, str) or q not in questions or questions[q][1] != "event"
        for q in joins
    ):
        raise ValueError("Invalid compositional question.")
    return model


def pack(model):
    _validate(model)
    return [VERSION, b85encode(zlib.compress(encode(model), 9)).decode()]


def unpack(program):
    if (
        len(program) != 2
        or program[0] != VERSION
        or not isinstance(program[1], str)
        or len(program[1]) > 32768
    ):
        raise ValueError("Invalid event program.")
    stream = zlib.decompressobj()
    try:
        obj = json.loads(stream.decompress(b85decode(program[1]), 65536))
    except (ValueError, zlib.error) as exc:
        raise ValueError("Corrupt event program.") from exc
    if not stream.eof or stream.unused_data:
        raise ValueError("Corrupt event program.")
    return _validate(obj)


def _trim(s, start, end):
    while start < end and s[start].isspace():
        start += 1
    while end > start and s[end - 1].isspace():
        end -= 1
    return start, end


def _split_request(prompt):
    if not isinstance(prompt, str) or len(prompt) > 800 or prompt.count("?") != 1:
        return None
    i = prompt.index("?")
    if not prompt[i + 1 :].strip():
        separators = list(re.finditer(r"[.;]\s+|\n+|\s+[—–-]\s+", prompt[:i]))
        if not separators:
            return None
        link = separators[-1]
        start, end = 0, link.start()
        q = prompt[link.end() : i]
    else:
        q = prompt[:i]
        start, end = i + 1, len(prompt)
    q = _clean(q)
    if not _phrase(q) or not re.search(r"\b(who|which|whom)\b", q):
        return None
    start, end = _trim(prompt, start, end)
    if end > start and prompt[end - 1] == ".":
        end -= 1
    if start >= end:
        return None
    return q, start, end


def _pieces(text, start, end, delimiter):
    cursor = start
    for split in delimiter.finditer(text, start, end):
        yield _trim(text, cursor, split.start())
        cursor = split.end()
    yield _trim(text, cursor, end)


def _actor_clause(text, start, end):
    match = ACTOR.match(text, start, end)
    if not match:
        return None
    name = match[1]
    # A capitalized modal such as Will in subject position can be a name.
    # The entire following predicate must independently match a learned form.
    if (name.lower() in (PRONOUN | PREFIX | BLOCK) - {"may", "will"}) or not text[
        match.end() : end
    ].islower():
        return None
    predicate = _clean(text[match.end() : end])
    if not _phrase(predicate) or BLOCK & set(predicate.split()):
        return None
    return dict(
        name=name,
        span=list(match.span(1)),
        predicate=predicate,
        evidence_span=[start, end],
        predicate_start=match.end(),
    )


def parse_training(prompt):
    parts = _split_request(prompt)
    if not parts:
        return None
    question, start, end = parts
    clauses = [
        _actor_clause(prompt, a, b)
        for a, b in _pieces(prompt, start, end, CLAUSE_BREAK)
    ]
    if (
        len(clauses) != 2
        or not all(clauses)
        or clauses[0]["name"] == clauses[1]["name"]
    ):
        return None
    return dict(question=question, clauses=clauses, actors=[c["name"] for c in clauses])


def _bind_question(question, model):
    exact = model["q"].get(question)
    possibilities = {tuple(exact)} if exact else set()
    for stem in model.get("joins", []):
        if question.startswith(stem + " "):
            suffix = question[len(stem) + 1 :]
            scope = model["scopes"].get(suffix)
            if scope:
                possibilities.add((model["q"][stem][0], scope))
    return possibilities.pop() if len(possibilities) == 1 else None


def _leading(text, start, end, scopes):
    raw = text[start:end]
    lead = re.match(r"([^,:;.]{1,68})([,:])\s*", raw)
    if lead:
        phrase = _clean(lead[1])
        stage = scopes.get(phrase)
        if stage is None and lead[2] == ":":
            # A section heading can use the common noun phrase in two
            # independently learned preposition forms.
            subject = phrase.removeprefix("the ")
            tagged = {
                (pre, scope)
                for surface, scope in scopes.items()
                for pre in ("in", "during")
                if surface.startswith(pre + " ")
                and surface[len(pre) + 1 :].removeprefix("the ") == subject
            }
            stages = {tag for _, tag in tagged}
            if len(tagged) >= 2 and len(stages) == 1:
                stage = stages.pop()
        finish = lead.end()
        marker_end = lead.end(1)
    else:
        # A comma may be omitted when the exact marker is followed
        # immediately by a named participant.
        match = re.match(r"(.{1,68}?)\s+(?=[A-Z][a-z]+[ \t]+)", raw)
        if not match:
            return None, start
        phrase = _clean(match[1])
        stage = scopes.get(phrase)
        finish = match.end()
        marker_end = match.end(1)
    if not stage or UNSAFE_SCOPE & set(phrase.split()):
        return None, start
    return dict(
        phrase=phrase, scope=stage, span=[start, start + marker_end]
    ), start + finish


def _read_fact(text, start, end, global_marker, model):
    # A clause can override a sentence prefix only when both refer to
    # the same explicit stage. Competing attachments defer.
    local, start = _leading(text, start, end, model["scopes"])
    fact = _actor_clause(text, start, end)
    if not fact:
        return None
    words = fact["predicate"]
    interpretations = []
    for predicate, rank in model["pred"].items():
        if words == predicate:
            interpretations.append((rank, None))
            continue
        if not words.startswith(predicate + " "):
            continue
        modifier = words[len(predicate) + 1 :]
        if modifier not in model["scopes"] or UNSAFE_SCOPE & set(modifier.split()):
            continue
        raw = text[fact["predicate_start"] : end]
        m = re.search(
            r"\s+".join(map(re.escape, modifier.split())) + r"\s*$", raw, re.I
        )
        if m:
            begin = fact["predicate_start"] + m.start()
            interpretations.append(
                (
                    rank,
                    dict(
                        phrase=modifier,
                        scope=model["scopes"][modifier],
                        span=[begin, end],
                    ),
                )
            )
    if len(interpretations) != 1:
        return None
    rank, tail = interpretations[0]
    marks = [m for m in (global_marker, local, tail) if m]
    if len({m["phrase"] for m in marks}) > 1:
        return None
    return dict(
        actor=fact["name"],
        span=fact["span"],
        rank=rank,
        scope=marks[0]["scope"] if marks else "event",
        markers=marks,
        evidence_span=fact["evidence_span"],
        predicate=words,
    )


def _facts(prompt, start, end, model):
    bound = []
    segments = list(_pieces(prompt, start, end, SENTENCE_BREAK))
    if len(segments) > 4:
        return None
    for sentence, (a, b) in enumerate(segments):
        marker = None
        for left, right in _pieces(prompt, a, b, re.compile(r";\s*")):
            prefix, left = _leading(prompt, left, right, model["scopes"])
            marker = prefix or marker
            shared = re.search(r",\s+both (.{1,64})$", prompt[left:right], re.I)
            if shared:
                phrase = _clean(shared[1])
                scope = model["scopes"].get(phrase)
                if (
                    not scope
                    or UNSAFE_SCOPE & set(phrase.split())
                    or (marker and marker["scope"] != scope)
                ):
                    return None
                marker = dict(
                    phrase=phrase,
                    scope=scope,
                    span=[left + shared.start(1), left + shared.end(1)],
                )
                right = left + shared.start()
            for c, d in _pieces(prompt, left, right, CLAUSE_BREAK):
                fact = _read_fact(prompt, c, d, marker, model)
                if not fact:
                    return None
                fact["sentence"] = sentence
                bound.append(fact)
    if not 2 <= len(bound) <= 4 or len({f["actor"] for f in bound}) < 2:
        return None
    return bound


def _groups(facts):
    groups = {}
    for f in facts:
        group = groups.setdefault(f["scope"], {})
        if f["rank"] in group or any(x["actor"] == f["actor"] for x in group.values()):
            return None
        group[f["rank"]] = f
    for group in groups.values():
        if len({f["sentence"] for f in group.values()}) > 1 and any(
            not f["markers"] for f in group.values()
        ):
            # Independent sentences need explicit evidence of shared event scope.
            return None
        marks = [m for f in group.values() for m in f["markers"]]
        if len({m["phrase"] for m in marks}) > 1:
            return None
        if len({tuple(m["span"]) for m in marks}) > 1 and any(
            {"a", "an", "each"} & set(m["phrase"].split()) for m in marks
        ):
            return None
    return groups


def _decision(groups, scope, rank):
    complete = {s: g for s, g in groups.items() if set(g) == {1, 2}}
    # A final supersedes preliminary evidence for an overall result.
    candidates = ("final", "event") if scope == "event" else (scope,)
    for stage in candidates:
        if stage in complete:
            if stage == "event" and len(groups) > 1:
                continue
            return (
                "answer",
                stage,
                complete[stage][rank],
                "Two distinct positions belong to this stage.",
            )
    # A result asserted directly for the decisive round also stands
    # on its own when another clause describes a different stage.
    if (
        len(groups) > 1
        and scope in ("event", "final")
        and rank in groups.get("final", {})
    ):
        return (
            "answer",
            "final",
            groups["final"][rank],
            "The requested position is explicit in the final.",
        )
    # Only explicitly attested preliminary positions may be returned.
    preliminary = groups.get("qualifying")
    if preliminary and scope in ("event", "final") and "final" not in groups:
        return (
            "scope_only",
            "qualifying",
            None,
            "The stated qualifying result does not establish a final result.",
        )
    if (
        preliminary
        and scope == "qualifying"
        and rank in preliminary
        and len(groups) > 1
    ):
        return (
            "answer",
            "qualifying",
            preliminary[rank],
            "This participant's qualifying position is explicit.",
        )
    return None


def evaluate(prompt, model):
    if any(model.get(bank) for bank in ("question_forms", "placing_forms", "frame_forms")):
        from moc_event_report import evaluate_report
        return evaluate_report(prompt, model)
    parts = _split_request(prompt)
    if not parts:
        return None
    question, start, end = parts
    request = _bind_question(question, model)
    if not request:
        return None
    facts = _facts(prompt, start, end, model)
    if not facts:
        return None
    groups = _groups(facts)
    if not groups:
        return None
    rank, scope = request
    selected = _decision(groups, scope, rank)
    if not selected:
        return None
    outcome, observer, value, reason = selected
    if value is None:
        words = {1: "first", 2: "second"}
        result = " and ".join(
            f"{v['actor']} placed {words[n]}"
            for n, v in sorted(groups[observer].items())
        )
        answer = (
            f"In qualifying, {result}. The final result is unknown from this passage."
        )
    else:
        answer = value["actor"]
    return dict(
        outcome=outcome,
        requested_rank=rank,
        requested_scope=scope,
        observed_scope=observer,
        question=question,
        facts=facts,
        actors=[f["actor"] for f in facts],
        reason=reason,
        selected_span=value["span"] if value else None,
        value=value["actor"] if value else None,
        event_groups=[
            dict(
                stage=k,
                members=[v["span"] for v in g.values()],
                evidence=(
                    "one reported participant"
                    if len(g) == 1
                    else "same sentence with compatible result clauses"
                    if len({v["sentence"] for v in g.values()}) == 1
                    else "matching explicit stage in separate statements"
                ),
            )
            for k, g in groups.items()
        ],
        scope_markers=[m for f in facts for m in f["markers"]],
        answer=answer,
        reader_contract_id=contract_id(key()),
        graph_contract_id=contract_id(select_key()),
    )


@lru_cache(maxsize=4)
def _reader(program):
    return unpack(program)


def infer(prompt, store):
    from moc_race_native_store import session

    if not isinstance(prompt, str) or not getattr(store, "path", None):
        return None
    try:
        return session(store).ask(prompt)
    except (OSError, ValueError) as exc:
        # Withhold this pathway if the qualified native image cannot be served.
        # Preserve the diagnostic for the owning app and the experiment trace.
        store.race_native_error = str(exc)
        return None


def handle(prompt, store, run, stage, admission):
    result = infer(prompt, store)
    if not result:
        return False
    admission(
        "hit",
        "Read two placing clauses and check the stage",
        "ok",
        contract=key(),
        receipt_contract_id=result["reader_contract_id"],
    )
    stage(
        "event_scope",
        "Join the reported positions and select the requested result",
        "ok",
        result,
    )
    run.update(
        route="moc",
        accepted=True,
        variant="event_scope",
        bindings=result,
        answer=result["answer"],
        reason=result["reason"],
        program=list(SELECTOR),
        contract_id=result["reader_contract_id"],
        prompt_rows=0,
        decode_rows=0,
    )
    return True
