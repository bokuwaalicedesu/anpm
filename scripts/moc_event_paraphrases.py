"""Verify additional surface forms by contrasting the teacher's two endpoints."""

from moc_role_teacher import call
from moc_event_teacher import classify, strings, clean, STAGE


def folder_for(folder):
    trial = folder / "contrast-v2"
    trial.mkdir(exist_ok=True)
    return trial


def stage_forms(folder):
    result = {}
    for scope, meaning in (
        (
            "qualifying",
            "a selection-only contest or round that determines who can compete in the later main event",
        ),
        (
            "final",
            "the title-deciding contest itself, the last event in which the championship is actually decided",
        ),
    ):
        _, forms = call(
            folder,
            "labels-" + scope,
            "You are explaining terminology. Write eight ordinary, idiomatic English prepositional phrases "
            "which refer EXPLICITLY to the indicated stage of a competition. Each is suitable at the start "
            "of a sentence immediately before a comma. Use 'in ...', 'at ...' or 'during ...'. "
            "Use concise natural language, vary the words, and include both noun and gerund expressions. "
            "Do not mention people, times of day, distances, standings, awards or who wins.",
            dict(stage_to_name=meaning),
            strings(8),
        )
        terms = [t for p in forms.values() if (t := clean(p))]
        _, contractions = call(
            folder,
            "ordinary-stages-" + scope,
            "Rephrase these actual prepositional modifiers as ordinary English, in the shortest "
            "possible natural way. Six different phrasings, each no more than THREE WORDS. "
            "Each must explicitly describe the same stage. Give complete short phrases "
            "beginning with 'in' or 'during'.",
            dict(meaning=meaning, phrases=terms),
            strings(6),
        )
        _, noun = call(
            folder,
            "round-name-" + scope,
            "Provide six different common complete noun phrases for this single competition round. "
            "Athletes are organized into groups. The event has preliminary and main stages. "
            "Give only the noun phrase (one to four words). Include both the specific word for "
            "the round and precise variants that refer to group races in this stage.",
            meaning,
            strings(6),
        )
        submitted = [t for p in noun.values() if (t := clean(p, 4))]
        natural = terms + [t for p in contractions.values() if (t := clean(p, 3))]
        result[scope] = list(
            dict.fromkeys(
                natural
                + ["in " + t for t in submitted]
                + ["in the " + t for t in submitted if not t.startswith("the ")]
                + [
                    "in " + t.split(" ", 1)[1]
                    for t in natural
                    if t.startswith("during ")
                ]
            )
        )
    return result


def ordinal_pair(plan):
    first = clean(plan["one"]).split()
    second = clean(plan["two"]).split()
    if len(first) != len(second):
        return None
    pairs = [(a, b) for a, b in zip(first, second) if a != b]
    return pairs[0] if len(pairs) == 1 else None


def new_predicates(folder, plan, pred):
    pair = ordinal_pair(plan)
    if not pair:
        return dict(pred)
    _, verbs = call(
        folder,
        "position-verbs",
        "Give six distinct everyday PAST TENSE verbs which can directly precede an ordinal in English "
        "to state a person's exact completed placing. Give the bare verb only. Exclude verbs that only "
        "describe progress before the finish.",
        dict(positions=list(pair), context=plan["topic"]),
        strings(6),
    )
    out = dict(pred)
    for phrase, rank in pred.items():
        tokens = phrase.split()
        if tokens.count(pair[rank - 1]) == 1 and all(
            t not in tokens for t in [pair[2 - rank]]
        ):
            swapped = " ".join(
                pair[2 - rank] if t == pair[rank - 1] else t for t in tokens
            )
            out.setdefault(swapped, 3 - rank)
    for literal in verbs.values():
        head = clean(literal, 1)
        if head:
            for rank, t in enumerate(pair, 1):
                out.setdefault(head + " " + t, rank)
    return out


def phase_evidence(folder, stages, initial, raw):
    # Accept a new phrase only when two independent phase classifications
    # both establish an *event type*, regardless of participant or outcome.
    updated = {t: s for s, items in stages.items() for t in items}
    all_cues = {**initial, **updated}
    # Shortened forms can omit a classifying noun. Ask about the phrase
    # independently; a natural earlier/later report must confirm it too.
    # Competitor roles and ordinal values never furnish a stage name.
    short_nouns = {
        word
        for phrases in raw.values()
        for t in phrases
        for word in t.removeprefix("in the ").split()[:-1]
    }
    permitted = set(updated) | {t for phrases in raw.values() for t in phrases}
    short = {
        k
        for k in initial
        if k.startswith("in ")
        and k.split(" ")[-1] in short_nouns
        and len(k.split()) <= 3
    }
    permitted |= short
    all_cues = {s: tag for s, tag in all_cues.items() if s in permitted}

    grade, ids = classify(
        folder,
        "round-names",
        "Each phrase has been proposed as a sentence-opening English phrase for the stage of an event. "
        "Test whether it GRAMMATICALLY identifies a selection-only round (PRELIMINARY), the "
        "explicit title-deciding round (DECISIVE) or an unqualified competition (EVENT). "
        "Use OTHER for a participant, ordinal place, award, a finish line, malformed determiner, "
        "a stage that could just as well be part of the final or any ambiguous word. A heat on "
        "its own can be held within a final. Words such as 'decisive' alone do not name an event.",
        all_cues,
        [*STAGE.values(), "OTHER"],
    )
    accepted = {
        t: s for t, s in all_cues.items() if grade[t] == STAGE[s] and (t in permitted)
    }
    # Independently assess the *entailment*, separate from the stage-vocabulary proposal.
    scopes = sorted(k for k, v in accepted.items() if v != "event")
    classes, extra = classify(
        folder,
        "entailment",
        "For each of these complete modifiers, choose its warranted reading in ordinary English. "
        "EARLIER ONLY selects a preliminary stage and leaves the ultimate result open. "
        "DECIDING ONLY specifies the final in which the ultimate result is decided. "
        "Use UNCERTAIN if the same literal phrase could reasonably refer to a final heat, "
        "practice, a time, participant, position, qualifier to the subject, an award or any other "
        "ambiguous reading. Reject ungrammatical or incomplete modifiers.",
        scopes,
        ["EARLIER ONLY", "DECIDING ONLY", "UNCERTAIN"],
    )
    accepted = {
        t: s
        for t, s in accepted.items()
        if s == "event"
        or classes[t] == ("EARLIER ONLY" if s == "qualifying" else "DECIDING ONLY")
    }
    canon = {}
    for s in ("qualifying", "final"):
        words = [t for t in accepted if accepted[t] == s and t in raw.get(s, ())]
        if not words:
            words = [t for t in accepted if accepted[t] == s]
        if not words:
            raise ValueError("Independent checks found no grammatical marker for " + s)
        # A full named phase, originally supplied as a complete phrase, is a
        # better contrast anchor than an incidental fragment of a predicate.
        canon[s] = min(
            words,
            key=lambda t: (
                0 if t.startswith("in the ") else 1,
                abs(len(t.split()) - 4),
                len(t),
                t,
            ),
        )
    return accepted, canon, ids + extra


def joined_questions(plan, cues, qs):
    qbank = dict(qs)
    for prefix in list(qs):
        rank, stage = qs[prefix]
        if stage != "event":
            continue
        # Borrow a direct-object slot from a complete teacher-authored
        # question and fill it only with a certified phase noun phrase.
        for marker, kind in cues.items():
            if kind != "event":
                continue
            _, _, noun = marker.partition(" ")
            if not noun.startswith("the ") or not prefix.endswith(" " + noun):
                continue
            stem = prefix[: -len(noun)].strip()
            if not stem or len(stem.split()) > 3:
                continue
            for scoped, phase in cues.items():
                if phase == "event" or not scoped.startswith("in "):
                    continue
                new = stem + " " + scoped[3:]
                if len(new.split()) <= 6:
                    qbank.setdefault(new, [rank, phase])
    return qbank


def rank_entailment(folder, plan, predicates):
    """Changes in label order can describe scoring or standing temporarily.
    Test whether the wording entails an official position even when a
    different finishing order is explicitly supplied.
    """
    illustrations = {
        t: "A report says: 'Lena "
        + t
        + ".' Later the official results for the same event show "
        "that Lena finished eighth of twenty participants. No result was amended. Can both reports be accurate?"
        for t in predicates
    }
    compatibility, ids = classify(
        folder,
        "position-counterexample",
        "Each separate question tests whether an event statement actually REQUIRES a particular finishing position. "
        "Answer COMPATIBLE if the two claims can both be true in a normal reading, including actions "
        "that happened first, scoring early or standing temporarily in a ranking. "
        "CONTRADICTION means the first statement established a COMPLETED position in the same event, "
        "so the different final placing contradicts it. If the words could mean either, answer COMPATIBLE.",
        illustrations.values(),
        ["COMPATIBLE", "CONTRADICTION"],
        size=3,
    )
    approved = {
        word
        for word in predicates
        if compatibility[illustrations[word]] == "CONTRADICTION"
    }
    pair = ordinal_pair(plan)
    if pair:

        def frame(text):
            return tuple("_ORDINAL_" if t in pair else t for t in text.split())

        bad = {frame(phrase) for phrase in predicates.keys() - approved}
        approved = {phrase for phrase in approved if frame(phrase) not in bad}
    return {t: predicates[t] for t in predicates if t in approved}, ids


def short_stages(folder, model, source, plan, by_rank):
    """Separate short stage references in individual stories that reverse the winning person."""
    from hashlib import sha256
    import json
    import re
    from moc_event_teacher import enum, line, obj

    audit = folder / "short-stages-v1"
    audit.mkdir(exist_ok=True)
    # Recover proposals previously judged as complete phase names. The loose
    # classification is nomination only. Each selected marker gets its own
    # anti-guessing trial instead of a batch of mostly identical passages.
    stages = {}
    for f in sorted(folder.glob("round-names-*.json")):
        row = json.loads(f.read_bytes())
        claims = json.loads(row["user"])
        labels = json.loads(row["native"]["answer"])
        for i, phrase in claims.items():
            tag = labels[i]
            if tag in (STAGE["final"], STAGE["qualifying"]) and re.fullmatch(
                r"in (?:the )?[a-z]+", phrase
            ):
                stages[phrase] = "final" if tag == STAGE["final"] else "qualifying"

    canonical = {
        s: min(
            (q for q, v in model["scopes"].items() if s == v),
            key=lambda q: (
                len(q.split()) < 4,
                0 if q.startswith("in the ") else 1,
                len(q),
                q,
            ),
        )
        for s in ("qualifying", "final")
    }
    ids, accepted, rejected, isolated = [], {}, [], {}
    policy = (
        "Read the literal evidence independently for the selection-only stage and for the "
        "title-deciding stage. They are separate competitions. Use UNKNOWN for the winner "
        "of a stage that has no reported result. The two named people can compete in both. "
        "Read the actual wording; never fill an unreported earlier or later result by extrapolating. "
        "Also say whether the exact stage modifier, including articles, is a complete idiomatic "
        "English stage phrase in prose. Standalone unfinished adjectives have grade MALFORMED."
    )
    for phrase, phase in sorted(stages.items()):
        digest = sha256(phrase.encode()).hexdigest()[:12]
        other = "final" if phase == "qualifying" else "qualifying"
        ok = True
        eligible_for_isolation = True
        for i, (lead, next_person) in enumerate([("Nora", "Sam"), ("Ravi", "Mina")]):
            evidence = line(
                lead, next_person, by_rank[1], by_rank[2], phrase, reverse=bool(i)
            )
            if i:
                # Opposite winner and explicit different phase in the second story.
                evidence = (
                    line(next_person, lead, by_rank[1], by_rank[2], canonical[other])
                    + " "
                    + evidence
                )
            names = enum(*sorted([lead, next_person, "UNKNOWN"]))
            uid, result = call(
                audit,
                "direct-" + digest + "-" + str(i),
                policy,
                {"passage": evidence, "modifier": phrase},
                obj(
                    {
                        "qualifying": names,
                        "final": names,
                        "form": enum("IDIOMATIC", "MALFORMED"),
                    }
                ),
            )
            ids.append(uid)
            eligible_for_isolation &= (
                result[phase] == lead and result["form"] == "IDIOMATIC"
            )
            if i:
                eligible_for_isolation &= result[other] == next_person
            ok &= result == {
                phase: lead,
                other: (next_person if i else "UNKNOWN"),
                "form": "IDIOMATIC",
            }
        if not ok and eligible_for_isolation:
            # With two answers in one JSON object, the teacher can copy the
            # supported person's name into the unsupported field. Reassess only
            # this single discrepancy; different participants win a separately
            # reported stage above and both grammar grades must already pass.
            readings = []
            for ix, (x, y) in enumerate([("Alva", "Olin"), ("Rene", "Ines")]):
                passage = line(x, y, by_rank[1], by_rank[2], phrase, reverse=bool(ix))
                for asked in ("qualifying", "final"):
                    meaning = {
                        "qualifying": "selection-only preliminary round",
                        "final": "title-deciding final",
                    }[asked]
                    question = (
                        "Does the passage explicitly report who placed first in the "
                        + meaning
                        + "?"
                    )
                    uid, result = call(
                        audit,
                        "isolated-" + digest + "-" + str(ix) + "-" + asked,
                        "Judge exactly one question about a passage. Preliminary and final standings can "
                        "be completely different. Supply the first-place name only when the passage "
                        "actually reports the specific stage that the question asks about. "
                        "An unreported stage has answer UNKNOWN.",
                        dict(passage=passage, question=question),
                        obj(dict(answer=enum(*sorted([x, y, "UNKNOWN"])))),
                    )
                    ids.append(uid)
                    readings.append(
                        result["answer"] == (x if asked == phase else "UNKNOWN")
                    )
            ok = all(readings)
            isolated[phrase] = readings
        if ok:
            accepted[phrase] = phase
        else:
            rejected.append(phrase)
    cues = {**model["scopes"], **accepted}
    for t in rejected:
        cues.pop(t, None)
    qs = dict(model["q"])

    # Generate questions for one cue at a time. Word-suffix matching here
    # would conflate "the X" with a rejected article-free "X".
    def questions_for(cues_to_test):
        nominations = {}
        events = {w: s for w, s in cues.items() if s == "event"}
        for surface, stage in sorted(cues_to_test.items()):
            generated = joined_questions(
                plan,
                {**events, surface: stage},
                {source["question"]: qs[source["question"]]},
            )
            nominations.update({q: v for q, v in generated.items() if v[1] != "event"})
        return nominations

    verify = questions_for(accepted)
    for q, (rank, phase) in sorted(verify.items()):
        other = "final" if phase == "qualifying" else "qualifying"
        ok = True
        digest = sha256(q.encode()).hexdigest()[:12]
        for i, (x, y) in enumerate([("Nora", "Sam"), ("Ravi", "Mina")]):
            passages = [
                line(x, y, by_rank[1], by_rank[2], canonical[phase], reverse=bool(i)),
                line(y, x, by_rank[1], by_rank[2], canonical[other], reverse=not i),
            ]
            text = (
                " ".join(reversed(passages) if i else passages)
                + " "
                + q.capitalize()
                + "?"
            )
            uid, reading = call(
                audit,
                "question-" + digest + "-" + str(i),
                "Read the complete passage. Different people win the two stages. "
                "Identify the one person who answers the precise question, using UNKNOWN "
                "if it is underspecified or ungrammatical.",
                text,
                obj(dict(person=enum(*sorted([x, y, "UNKNOWN"])))),
            )
            ids.append(uid)
            ok &= reading["person"] == (x if rank == 1 else y)
        if ok:
            qs[q] = [rank, phase]
        else:
            qs.pop(q, None)
    for q in questions_for({t: stages[t] for t in rejected}):
        if q not in verify:
            qs.pop(q, None)
    joins = set(model["joins"]) & qs.keys()
    # A clear short question can be a prefix of the original question
    # even if it ends in a transitive verb. Do not assume a stage suffix
    # can attach to it: test both phases in passages with opposite results.
    base_questions = [
        q
        for q, (rank, phase) in qs.items()
        if phase == "event"
        and source["question"].startswith(q + " ")
        and q not in joins
    ]
    anchors = {}
    for scope in ("qualifying", "final"):
        words = [t for t, v in accepted.items() if v == scope]
        if words:
            anchors[scope] = min(words, key=lambda w: (len(w.split()), len(w), w))
    extra_joins = []
    for q in base_questions if len(anchors) == 2 else ():
        rank = qs[q][0]
        ok = True
        for phase, marker in anchors.items():
            other = "final" if phase == "qualifying" else "qualifying"
            digest = sha256((q + " " + marker).encode()).hexdigest()[:12]
            for i, (x, y) in enumerate([("Alva", "Olin"), ("Rene", "Ines")]):
                evidence = [
                    line(x, y, by_rank[1], by_rank[2], anchors[phase], reverse=bool(i)),
                    line(y, x, by_rank[1], by_rank[2], anchors[other], reverse=not i),
                ]
                prompt = (
                    " ".join(reversed(evidence) if i else evidence)
                    + " "
                    + q.capitalize()
                    + " "
                    + marker
                    + "?"
                )
                uid, response = call(
                    audit,
                    "attach-" + digest + "-" + str(i),
                    "Answer the precise question using only the supplied two-stage results. "
                    "Use UNKNOWN if the winner cannot be established.",
                    prompt,
                    obj(dict(person=enum(*sorted([x, y, "UNKNOWN"])))),
                )
                ids.append(uid)
                ok &= response["person"] == (x if rank == 1 else y)
        if ok:
            joins.add(q)
            extra_joins.append(q)
    # Verb-phrase truncations can accidentally introduce incomplete questions.
    # Blind grammatical grading is restricted to questions without a separate
    # one-at-a-time certification. Every grade can only remove an expression.
    check = sorted(
        q for q in qs if q not in verify and q not in joins and q != source["question"]
    )
    quality, receipts = classify(
        audit,
        "complete-question",
        "Is this exact text a COMPLETE, IDIOMATIC English question with a determinate answer "
        "type without adding any missing word? Some entries are truncated before the "
        "required noun or object. A bare participle following an article is not a noun. "
        "A valid question can ask simply for the person who finished first or finished "
        "second. Reject questionable forms and missing articles as FRAGMENT.",
        check,
        ["COMPLETE", "FRAGMENT"],
        size=4,
    )
    ids.extend(receipts)
    fragments = [q for q in check if quality[q] != "COMPLETE"]
    for q in fragments:
        qs.pop(q)
    # A stage named by format (e.g. competition in groups) need not imply
    # selection. Ask whether this exact name could also describe an ultimate
    # title-deciding stage. A positive counterexample withholds the marker.
    suspect = [m for m, s in cues.items() if s == "qualifying" and m not in accepted]
    readings, receipts = classify(
        audit,
        "selection-format",
        "For each stage modifier, consider a competition where the organizers use the named "
        "stage to determine the overall champion by its own results, with no separate later "
        "final. Is that compatible with the ordinary English modifier? If it expresses format, "
        "grouping, location, time, or something ambiguous, choose COMPATIBLE. A modifier "
        "that explicitly means preliminary or qualifying asserts an earlier selection phase; "
        "then choose CONTRADICTION. If unsure, choose COMPATIBLE.",
        suspect,
        ["COMPATIBLE", "CONTRADICTION"],
        size=3,
    )
    ids.extend(receipts)
    lost = [m for m in suspect if readings[m] != "CONTRADICTION"]
    for m in lost:
        old = cues.pop(m)
        # Conversely, prohibit a direct-object question made from the
        # rejected stage name even if its syntax was grammatical.
        for q in questions_for({m: old}):
            qs.pop(q, None)
    revised = dict(model, scopes=cues, q=qs, joins=sorted(joins & qs.keys()))

    return revised, dict(
        ids=ids,
        supported=accepted,
        withheld=rejected,
        isolated=isolated,
        short_questions={q: qs[q] for q in verify if q in qs},
        attached=extra_joins,
        fragments=fragments,
        selection_not_entailed=lost,
    )
