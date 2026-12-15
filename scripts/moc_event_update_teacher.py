"""Extend an admitted two-place event reader from a verified, ordinary fallback."""

from copy import deepcopy
from hashlib import sha256
import json
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import obj, STRING
from moc_event_scope import _split_request, _pieces, _actor_clause, _bind_question
from moc_event_scope import CLAUSE_BREAK, UNSAFE_SCOPE, evaluate, key
from moc_event_teacher import ORDER, QUESTION_CODES, STAGE, clean, enum
from moc_role_teacher import call
from moc_router_cycle import _lock, _read, _save


VERSION = "event-reader-extension.v1"
PARTS = {
    "pred": "a complete predicate after a participant's name, asserting a completed, unambiguous placing",
    "q": "a complete grammatical question about one person's completed placing",
    "scopes": "a scope modifier before a clause, indicating which round its results describe",
}


def segments(prompt):
    split = _split_request(prompt)
    if not split:
        return None
    q, start, end = split
    # Only complete results with two named people and an optional leading stage are eligible.
    # New stage wording must be proposed and contrast-tested by the connected teacher.
    match = re.match(
        r"([A-Za-z][A-Za-z' -]{0,66}),\s+(?=[A-Z][a-z]+\s)", prompt[start:end]
    )
    modifier = ""
    if match:
        modifier = clean(match[1])
        if not modifier or UNSAFE_SCOPE & set(modifier.split()):
            return None
        start += match.end()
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
    return dict(
        q=q,
        pred=[c["predicate"] for c in clauses],
        scopes=modifier,
        names=[c["name"] for c in clauses],
    )


def missing(source, model):
    parts = [("pred", t) for t in source["pred"]]
    if source["scopes"]:
        parts.append(("scopes", source["scopes"]))
    recognized = sum(t in model[k] for k, t in parts)
    unknown = [(k, t) for k, t in parts if t not in model[k]]
    if not _bind_question(source["q"], model):
        unknown.append(("q", source["q"]))
    else:
        recognized += 1
    return list(dict.fromkeys(unknown)) if recognized else []


def folder_for(store, item):
    identity = contract_id(teacher_configuration())
    return (
        store.path
        / VERSION
        / identity
        / contract_id([item["teacher_id"], item["prompt"]])
    )


def probe(folder, label, policy, data, options):
    _, result = call(
        folder,
        label + "-" + contract_id([policy, data, options])[:20],
        policy,
        data,
        obj(dict(result=enum(*options))),
    )
    return result["result"]


def interpretation(folder, kind, phrase, topic):
    policies = {
        "pred": (
            "Judge the entire phrase independently. Following a name, does it state that person's "
            "unconditional, completed overall placing in this kind of event? ONE means first place, "
            "TWO means second place. Give OTHER for transient leads, predictions, different awards, "
            "extra conditions, a specific named stage, corrections, ties or ambiguity.",
            [*ORDER, "OTHER"],
        ),
        "q": (
            "Read this complete question. Classify its requested position (ONE is first, TWO is second) "
            "and explicit stage. EVENT means overall or unspecified, PRELIMINARY specifically asks "
            "about qualifying, DECISIVE specifically asks about the final. OTHER for additional "
            "conditions, subgroups, incomplete grammar or uncertainty.",
            [*QUESTION_CODES, "OTHER"],
        ),
        "scopes": (
            "Classify the complete modifier. PRELIMINARY explicitly denotes a qualifying stage for "
            "a later final. DECISIVE explicitly denotes the title-deciding round. EVENT explicitly "
            "means the event overall. OTHER for descriptions of a different event, practice, earlier "
            "time, group membership, location, hypothetical stages, or ambiguity.",
            [*STAGE.values(), "OTHER"],
        ),
    }
    policy, options = policies[kind]
    label = probe(
        folder, "interpret-" + kind, policy, dict(topic=topic, text=phrase), options
    )
    if label == "OTHER":
        return None
    if kind == "pred":
        return 1 + ORDER.index(label)
    if kind == "q":
        return list(QUESTION_CODES[label])
    return next(k for k, v in STAGE.items() if v == label)


def role_witness(folder, kind, phrase, value):
    def winner(story, question, choices):
        return probe(
            folder,
            "witness-" + kind,
            "Answer the question based only on the text. Pick the exact person's name if the passage "
            "establishes the answer, otherwise UNKNOWN. A preliminary finish does not establish a final result.",
            dict(story=story, question=question),
            [*choices, "UNKNOWN"],
        )

    if kind == "pred":
        rank = value
        for actor in ("Zora", "Bram"):
            asked = "Who finished " + ("first" if rank == 1 else "second") + "?"
            if winner(actor + " " + phrase + ".", asked, ["Zora", "Bram"]) != actor:
                return False
        other = "second" if rank == 1 else "first"
        possible = probe(
            folder,
            "counterexample",
            "Could both statements truthfully describe the same competitor "
            "in ONE ordinary completed race, with no tie, ruling change or disqualification? "
            "Consider whether one describes only a score, expectation or temporary position.",
            ["Bram " + phrase + ".", f"Bram finished {other} in that same race."],
            ["YES", "NO"],
        )
        return possible == "NO"

    if kind == "q":
        rank, wanted = value
        for first, second in (("Nora", "Dax"), ("Dax", "Nora")):
            decisive = f"{first} finished first and {second} came second"
            preliminary = f"{second} finished first and {first} came second"
            if wanted == "event":
                story = f"In the race, {decisive}."
            else:
                story = f"In qualifying, {preliminary}. In the final, {decisive}."
            placing = (second, first) if wanted == "qualifying" else (first, second)
            if winner(story, phrase + "?", [first, second]) != placing[rank - 1]:
                return False
        # Timing-line order, scoring and official results can diverge. An official
        # placing reader cannot learn a question about one of the other quantities.
        label = {"qualifying": "qualifying", "final": "the final", "event": "the race"}[
            wanted
        ]
        for a, b in (("Vera", "Nolan"), ("Nolan", "Vera")):
            story = (
                f"In {label}, {a} crossed the finish line first; {b} crossed second. "
                f"A time penalty changed the order. The official standings are {b} in first place "
                f"and {a} in second place."
            )
            if winner(story, phrase + "?", [a, b]) != (b if rank == 1 else a):
                return False
        return (
            winner(
                "Nora and Dax plan to race next week.", phrase + "?", ["Nora", "Dax"]
            )
            == "UNKNOWN"
        )

    # Ask the known and the missing result on separate calls. Batched answers can copy
    # one winner into both slots and accidentally collapse the preliminary/final boundary.
    for first, second in (("Mara", "Tomas"), ("Tomas", "Mara")):
        fact = (
            f"{phrase.capitalize()}, {first} finished first and {second} came second."
        )
        q = {
            "event": "Who won the race?",
            "qualifying": "Who won qualifying?",
            "final": "Who won the final?",
        }[value]
        if winner(fact, q, [first, second]) != first:
            return False
        if value != "event":
            other = (
                "Who won the final?" if value == "qualifying" else "Who won qualifying?"
            )
            if winner(fact, other, [first, second]) != "UNKNOWN":
                return False
    return True


def alternatives(folder, kind, surface, topic):
    _, reply = call(
        folder,
        "paraphrase-" + contract_id([kind, surface])[:20],
        "Suggest three distinct natural English rephrasings preserving every role, placing, stage and "
        "condition of the given text. Include an ordinary short idiom if possible. Use the supplied "
        "grammatical slot exactly. No proper names, no added assumptions, no explanation.",
        dict(slot=PARTS[kind], text=surface, topic=topic),
        obj(dict(short=STRING, conversational=STRING, alternative=STRING)),
    )
    return list(dict.fromkeys(z for x in reply.values() if (z := clean(x))))


def complete(folder, item, model, source):
    unknown = missing(source, model)
    delta = {k: {} for k in PARTS}
    read = deepcopy(model)
    checks = []
    for kind, phrase in unknown:
        meaning = interpretation(folder, kind, phrase, model["topic"])
        if meaning is None or not role_witness(folder, kind, phrase, meaning):
            raise ValueError("Source wording failed independent checks: " + phrase)
        delta[kind][phrase] = meaning
        forms = alternatives(folder, kind, phrase, model["topic"])
        for form in forms:
            if form == phrase or form in model[kind] or form in delta[kind]:
                continue
            if kind == "scopes" and UNSAFE_SCOPE & set(form.split()):
                continue
            if kind == "q" and not re.search(r"\b(who|which|whom)\b", form):
                continue
            candidate = interpretation(folder, kind, form, model["topic"])
            accepted = candidate == meaning and role_witness(
                folder, kind, form, meaning
            )
            checks.append(dict(part=kind, wording=form, agrees=accepted))
            if accepted:
                delta[kind][form] = candidate
    for kind, entries in delta.items():
        read[kind].update(entries)
    bound = evaluate(item["prompt"], read)
    if not bound:
        raise ValueError("The complete source still cannot be interpreted.")
    actors = source["names"]
    reply = probe(
        folder,
        "foreground",
        "Extract what the visible reply actually says about the specifically REQUESTED placing. "
        "Return the one named person the reply identifies for that question. Mentioning another "
        "competitor or a qualifying result does not make them the winner of the final. If the reply "
        "explicitly says the requested result cannot be determined choose UNKNOWN. Otherwise OTHER.",
        dict(question=source["q"], reply=item["teacher_answer"]),
        [*actors, "UNKNOWN", "OTHER"],
    )
    if reply != (bound["value"] or "UNKNOWN"):
        raise ValueError("Foreground answer disagrees with the proposed result.")
    return delta, checks


def _accepted(extension):
    return dict(
        decision="admitted",
        rules=[],
        proposed_domain=key()["domain"],
        contract_id=extension,
        parent=contract_id(key()),
        reason="Inkling verified new language for the existing race reader.",
    )


def _evidence(item, store, folder, proof):
    return dict(
        source=VERSION,
        teacher_request_id=item["teacher_id"],
        teacher_answer_sha256=sha256(item["teacher_answer"].encode()).hexdigest(),
        proof=contract_id(proof),
        source_path=str(folder.relative_to(store.path)),
    )


def recover(item, store, folder, identity, source):
    """Recognize this observation's completed admission after an interrupted worker."""
    from moc_event_scope import infer

    path = folder / "proof.json"
    if not path.is_file():
        return None
    proof = _read(path)
    native_id = item["teacher_id"]
    canonical_job = sha256(("request" + chr(0) + native_id).encode()).hexdigest()
    if (
        item.get("id", canonical_job) != proof.get("job_id", canonical_job)
        or proof.get("schema") != VERSION
        or proof.get("teacher") != identity
        or proof.get("prompt") != item["prompt"]
        or proof.get("source_id") != native_id
        or proof.get("source_sha256")
        != sha256(item["teacher_answer"].encode()).hexdigest()
    ):
        return None
    # infer traverses the live, validated link and reports the exact language extensions
    # used by this source. A disconnected or superseded record cannot claim the job.
    result = infer(item["prompt"], store)
    if not result:
        return None
    evidence = _evidence(item, store, folder, proof)
    matching = [
        digest
        for digest in result.get("used_language_extensions", [])
        if store.lookup_id(digest)["provenance"] == evidence
    ]
    if len(matching) != 1:
        return None
    comparisons = [
        (name, uid)
        for name, uid in proof["receipts"].items()
        if re.fullmatch(r"foreground-[0-9a-f]{20}[.]json", name)
    ]
    if len(comparisons) != 1:
        return None
    name, uid = comparisons[0]
    if not (folder / name).is_file():
        return None
    saved = _read(folder / name)
    decision = saved["native"]
    if (
        decision["id"] != uid
        or decision.get("teacher_identity") != identity
        or json.loads(saved["user"])
        != {"question": source["q"], "reply": item["teacher_answer"]}
        or json.loads(decision["answer"]).get("result")
        != (result["value"] or "UNKNOWN")
    ):
        return None
    return _accepted(matching[0])


def qualify(item, store, guess):
    from moc_event_updates import load_model, admit_delta

    source = segments(item["prompt"])
    if not source:
        return None
    identity = teacher_configuration()
    if (
        item.get("teacher_adapter", identity["adapter"]) != identity["adapter"]
        or item.get("teacher_identity")
        and item["teacher_identity"] != identity
    ):
        return None
    folder = folder_for(store, item)
    model = load_model(store)
    if not model or not (missing(source, model) or (folder / "proof.json").is_file()):
        return None
    with _lock(folder / "learn.lock", blocking=True):
        try:
            model = load_model(store)
            if not model:
                return None
            if not missing(source, model):
                return recover(item, store, folder, identity, source)
            delta, alternatives_checked = complete(folder, item, model, source)
            receipts = {
                f.name: _read(f)["native"]["id"]
                for f in sorted(folder.glob("*.json"))
                if f.name != "proof.json"
            }
            proof = dict(
                schema=VERSION,
                teacher=identity,
                prompt=item["prompt"],
                source_id=item["teacher_id"],
                source_sha256=sha256(item["teacher_answer"].encode()).hexdigest(),
                delta=delta,
                alternatives=alternatives_checked,
                receipts=receipts,
            )
            canonical_job = sha256(
                ("request" + chr(0) + item["teacher_id"]).encode()
            ).hexdigest()
            if item.get("id", canonical_job) != canonical_job:
                proof["job_id"] = item["id"]
            _save(folder / "proof.json", proof)
            evidence = _evidence(item, store, folder, proof)
            extension = admit_delta(store, delta, evidence)
            if store.lookup_id(extension)["provenance"] != evidence:
                raise ValueError(
                    "The same wording was already admitted by another observation."
                )
            return _accepted(extension)
        except (KeyError, ValueError) as exc:
            return dict(
                decision="withheld", rules=[], proposed_domain=guess, reason=str(exc)
            )
