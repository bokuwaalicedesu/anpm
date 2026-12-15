"""Extend an existing binary role reader after a normal fallback.

All content comes from earlier lessons or the new fallback. Unknown
modifiers are never stripped at serving time: teaching tries whole
statements with a *literal* shared modifier in different frames.
"""

import itertools
import re
from collections import defaultdict
from moc_role_projection import (
    _signature,
    read_field,
    readers,
    choose,
    pack,
    unpack,
    emit,
    parse,
    reader_key,
)
from moc_role_teacher import test, publish, named_answer
from moc_role_language import GRAMMAR, root


def terms(text):
    return set(text.split()) - GRAMMAR


def lexical(group):
    return {root(t) for line in group for t in terms(line)}


def split_context(event, bank):
    # Match whole additional noun groups at specific positions. Discover
    # the removed group's content only by aligning to pre-existing evidence.
    if event in bank:
        return None
    for pattern in (r" in (?:a|an|the) ([a-z]+(?: [a-z]+)?)$", r" the ([a-z]+) "):
        hit = re.search(pattern, event)
        if hit:
            base = event[: hit.start()] + (
                " " + event[hit.end() :] if hit.end() < len(event) else ""
            )
            if base in bank:
                return hit[1], base
    return None


def event_exercises(m, e, context):
    yield e
    if not context:
        return
    adjective, base = context
    # Candidate statements retain every modifier. Each additional
    # statement must pass both opposed questions in two name orders.
    for sentence in m["e"]:
        if len(terms(sentence)) != 1 or not sentence.endswith("@1"):
            continue
        yield sentence + " in the " + adjective
        if " a " in e:
            yield sentence + " in a " + adjective
    for anchor in m["anchors"]:
        if not anchor.startswith("who ") or len(anchor.split()) != 2:
            return
    # An alternate insertion site must appear in an earlier statement.
    for sentence in m["e"]:
        hit = re.search(r" the ([a-z]+) ", sentence)
        if hit and sentence[: hit.start()] + " " + sentence[hit.end() :] in m["e"]:
            yield sentence[: hit.start(1)] + adjective + sentence[hit.end(1) :]


def extra_questions(m, q, scope):
    yield q
    if scope:
        for anchor in m["anchors"]:
            if len(anchor.split()) == 2:
                yield anchor + " the " + scope
                yield anchor + " the " + scope.split()[-1]
    for kind, a, b in m.get("transform", ()):
        if kind == "word":
            for u, v in ((a, b), (b, a)):
                words = q.split()
                if words.count(u) == 1:
                    changed = " ".join(v if x == u else x for x in words)
                    # Confirm this alternative exists in the parent's
                    # questions in the same immediate lexical environment.
                    i = words.index(u)
                    if i and any(
                        " " + words[i - 1] + " " + v + " " in " " + x + " "
                        for x in m["q"]
                    ):
                        yield changed


def align(f, m):
    q, e = f["question"], f["event"]
    aq = read_field(m, "q", q)
    ae = read_field(m, "e", e)
    # Select the possible owner from overlapping content. No role
    # assignment is taken from this candidate search.
    known_q = lexical(m["q"])
    known_e = lexical(m["e"])
    stop = {root(t) for t in ("is", "are", "were", "than", "be")}
    if not (aq or lexical((q,)) & (known_q - stop)) or not (
        ae or lexical((e,)) & ((known_e | known_q) - stop)
    ):
        return None
    if all(re.fullmatch(r"@0 (?:is|was) [a-z]+ than @1", y) for y in m["e"]):
        if (
            not ae
            or lexical((q,)) - known_q
            or re.search(r"\b(?:is|was) (?:is|was)\b", q)
        ):
            raise ValueError(
                "Comparison uses a different property or unsupported condition."
            )
    context = split_context(e, m["e"])
    scope = context[0] if context else ""
    support = known_e | known_q
    if q in m.get("veto_q", []) or e in m.get("veto_e", []):
        raise ValueError("Conflicting earlier trials. Keep the original abstention.")
    if lexical((context[1] if context else e,)) - support:
        raise ValueError("Unverified extra context in the assertion.")
    q_unknown = lexical((q,)) - support - lexical((scope,))
    if q_unknown and not (
        ae
        and len(terms(e)) == 1
        and len(q_unknown) == 1
        and any(q.startswith(a + " the ") for a in m["anchors"])
    ):
        raise ValueError("Unresolved question scope.")
    # Never borrow a context-specific question across inconsistent named
    # events. Only two-word anchors license the article suffix form.
    required = next(
        (
            q[len(a) + 5 :]
            for a in m["anchors"]
            if len(a.split()) == 2 and q.startswith(a + " the ")
        ),
        None,
    )
    if scope and required and required not in (scope, scope.split()[-1]):
        raise ValueError("Question names a different event.")
    if required and not scope and len(terms(e)) > 1 and not terms(required) <= terms(e):
        raise ValueError("Question scope missing from assertion.")
    return (context, q_unknown, aq, ae)


def bind(f, m, slot, trial, rows, actor):
    q, e = f["question"], f["event"]
    context, unknown, query, action = trial
    table = m["table"]
    anchors = m["anchors"]
    labels = defaultdict(list)
    for row in rows:
        labels[row["q"], row["e"]].append(row["index"])

    def confirmed(w, y, i):
        return labels[w, y] == [i, i]

    def action_bit(y):
        valid = [
            a
            for a in range(2)
            if all(confirmed(w, y, choose(table, b, a)) for b, w in enumerate(anchors))
        ]
        return valid[0] if len(valid) == 1 else None

    be = action_bit(e)
    if be is None or (action and action[0] != be):
        raise ValueError("Opposed questions disagreed when actors changed.")
    bq = next(b for b in range(2) if choose(table, b, be) == f["actors"].index(actor))
    if not confirmed(q, e, choose(table, bq, be)) or (query and query[0] != bq):
        raise ValueError("Original answer did not survive the actor and request swaps.")
    events = {e: be}
    for y in sorted({row["e"] for row in rows} - {e}):
        b = action_bit(y)
        old = read_field(m, "e", y)
        if b is None or (old and old[0] != b):
            continue
        skel = split_context(y, m["e"])
        if skel and m["e"][skel[1]] != b:
            continue
        events[y] = b
    if context and be != m["e"][context[1]]:
        raise ValueError("Context changed event orientation.")
    return dict(
        parent=slot,
        fingerprint=_signature(tuple(pack(m))),
        topic=m["topic"],
        anchors=anchors,
        q={**dict(zip(anchors, (0, 1))), q: bq},
        e=events,
        table=table,
        transform=[t for t in m["transform"] if t[0] == "prefix"],
        veto_q=m["veto_q"],
        veto_e=m["veto_e"],
    )


def bridge(folder, item, store, f):
    q, e = f["question"], f["event"]
    candidates = []
    for slot, model in readers(store):
        if "parent" in model:
            continue
        match = align(f, model)
        if match:
            candidates.append((slot, model, match))
    if not candidates:
        return None
    if len(candidates) != 1:
        raise ValueError("Multiple possible role readers.")
    slot, m, trial = candidates[0]
    context, unknown, rq, ae = trial
    authored = []
    if unknown:
        # Even an implicit label must have independent support in the
        # parent lesson. Pair it only with this specific unqualified frame.
        import json
        from moc_context_links import contract_id

        parent = store.lookup_id(contract_id(reader_key(slot)))
        record = parent["provenance"]
        src = (store.path / record["source_path"] / "qualification.json").resolve()
        if not src.is_relative_to(store.path.resolve()) or not src.is_file():
            raise ValueError("Parent proofs are unavailable.")
        proof = json.loads(src.read_bytes())
        if record["proof"] != contract_id(proof):
            raise ValueError("Parent proof changed.")
        authored = proof["bank"]["witnesses"]["authored"]
        if q not in authored:
            raise ValueError("Implicit category lacks separate teacher evidence.")
    new_e = [
        t
        for t in dict.fromkeys(event_exercises(m, e, context))
        if t not in m["veto_e"] and parse(q + "? " + emit(t, f["actors"]))
    ][:14]
    if ae and not unknown:
        # New word order with a known object. Verify both directions.
        alt = next(t for t, x in m["e"].items() if x != ae[0])
        new_e.append(alt)
    first = set(itertools.product(m["anchors"], new_e, range(2)))
    first.update((q, e, i) for i in range(2))
    readings = test(folder, "additional-event", first)
    data = bind(f, m, slot, trial, readings, named_answer(item, f))
    queries = set(extra_questions(m, q, context[0] if context else None))
    if not unknown:
        queries.update(w for w in m["q"] if len(terms(w)) == 1)
    queries = sorted(queries - set(m["anchors"]) - set(m["veto_q"]))
    opp = next((t for t, b in data["e"].items() if b != data["e"][e]), None)
    witnesses = list(dict.fromkeys([e, opp or e]))
    further = set(itertools.product(queries, witnesses, range(2))) - first
    answers = readings + test(folder, "additional-question", further)
    narrow = False
    for w in queries:
        subset = [r for r in answers if r["q"] == w and r["e"] in witnesses]
        ok = [
            b
            for b in range(2)
            if len(subset) == 2 * len(witnesses)
            and all(
                choose(m["table"], b, data["e"][r["e"]]) == r["index"] for r in subset
            )
        ]
        prior = read_field(m, "q", w)
        if (
            len(ok) != 1
            or (prior and ok[0] != prior[0])
            or (w == q and ok[0] != data["q"][w])
        ):
            if w == q:
                # A contradiction on another frame must prevent transfer
                # to it. If the original frame is already independently
                # known, test *only* that frame with fresh actors before
                # considering a bounded, frame-specific lesson.
                if not ae or not opp or rq:
                    raise ValueError("The new question failed on the reverse relation.")
                extra = test(
                    folder, "narrow-question", [(q, e, i) for i in range(2, 6)]
                )
                idx = choose(m["table"], data["q"][q], ae[0])
                if len(extra) != 4 or any(r["index"] != idx for r in extra):
                    raise ValueError(
                        "Conflicting readings even within the original frame."
                    )
                answers.extend(extra)
                narrow = True
            continue
        data["q"][w] = ok[0]
    # Extend unscoped interrogatives only after both orientations
    # confirmed them. Qualified questions stay inside their literal context.
    if narrow:
        data["e"] = {e: data["e"][e]}
        data["transform"] = []
        data["q"] = {**dict(zip(m["anchors"], (0, 1))), q: data["q"][q]}
    elif (
        ae and opp and not unknown and not context and lexical((q,)) <= lexical(m["q"])
    ):
        data["e"].update(m["e"])
    assert unpack(pack(data)) == data
    proof = dict(
        source=item["prompt"],
        parent=slot,
        context=context,
        implicit=(q in authored),
        outcomes=answers,
    )
    if narrow:
        proof["narrow"] = (
            "Opposite frame disputed. Six fresh swapped readings confirmed only this frame."
        )
    decision = publish(folder, item, store, data, proof)
    if narrow:
        decision["reason"] = proof["narrow"]
    return decision
