"""Acquire a two-part, stage-scoped result from checked teacher examples."""

from hashlib import sha256
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id, remember
from moc_count_guard_language import obj, STRING
from moc_role_teacher import call
from moc_router_cycle import _lock, _save


def enum(*options):
    return {"type": "string", "enum": list(options)}


def strings(count):
    return obj({str(i): STRING for i in range(count)})


def clean(text, limit=10):
    words = " ".join(text.strip().rstrip(".?").lower().split())
    return (
        words
        if re.fullmatch(r"[a-z0-9]+(?:[- '][a-z0-9]+)*", words)
        and len(words.split()) <= limit
        else ""
    )


def lesson_folder(store, prompt):
    from moc_event_scope import VERSION

    return (
        store.path
        / VERSION
        / contract_id(teacher_configuration())
        / sha256(prompt.encode()).hexdigest()
    )


def propose(folder, prompt):
    _, plan = call(
        folder,
        "source",
        "Two named subjects must occupy distinct, completed numbered positions ONE and TWO "
        "in the very same ordered event. Does that describe the complete evidence? "
        "Mark usable only when the question asks which single subject had one of these positions, "
        "and both clauses indicate completed results. Label each clause's ordinal as ONE or TWO, "
        "identify the answer by name, supply the brief event topic and give the simplest questions "
        "to ask for each of these two positions. Do not insert any personal names into either question.",
        prompt,
        obj(
            dict(
                usable=enum("yes", "no"),
                first_clause=enum("ONE", "TWO", "OTHER"),
                second_clause=enum("ONE", "TWO", "OTHER"),
                answer=STRING,
                topic=STRING,
                one=STRING,
                two=STRING,
            )
        ),
    )
    return plan


def propose_words(folder, prompt, plan):
    predicates, markers, questions = {}, {}, {}
    for rank in (1, 2):
        _, terms = call(
            folder,
            f"predicate-{rank}",
            "Supply twelve varied natural verb phrases that directly assert the exact COMPLETED position "
            "provided. Each phrase must follow a participant's name as its entire predicate. "
            "Mix different common verbs, and short and longer idiomatic ways to state that precise "
            "position. Preserve this kind of event. Omit names, phase, setting and punctuation. "
            "Exclude leading temporarily, moving into position, ties, negative statements or intentions.",
            dict(source=prompt, position=rank),
            strings(12),
        )
        predicates[rank] = list(terms.values())
    for scope, meaning in [
        (
            "qualifying",
            "a PRELIMINARY QUALIFYING stage only, separate from the final result",
        ),
        ("final", "the FINAL DECISIVE stage only, separate from qualification"),
        ("event", "the ordinary EVENT itself, with no specific stage"),
    ]:
        _, terms = call(
            folder,
            "scope-" + scope,
            "Supply eight short grammatical prepositional phrases of the kind 'in ...' or 'during ...' "
            "that specify exactly the requested scope of this specific event. The phrases must work "
            "before a comma at the start or after a result at the end of a sentence. "
            "Vary definite articles, short nouns, common alternatives and conventional wording. "
            "Exclude locations, order-of-time adverbs, other activities and incomplete noun phrases.",
            dict(source=prompt, meaning=meaning),
            strings(8),
        )
        markers[scope] = list(terms.values())
        for rank in (1, 2):
            _, qs = call(
                folder,
                f"question-{scope}-{rank}",
                "Write nine natural short questions asking for exactly the single person with the "
                "specified completed position in the specified scope. Mix simple verbs, WH phrases, "
                "rank descriptions, place names and nouns for the participant's role. Use the fewest "
                "words natural for each phrasing. Exclude any explanation, pronouns referring to names "
                "and requests for several pieces of information. For a restricted stage the question "
                "must explicitly ask for the result of that stage.",
                dict(source=prompt, position=rank, scope=meaning),
                strings(9),
            )
            questions[rank, scope] = list(qs.values())
    return predicates, markers, questions


def nominations(groups, mandatory=()):
    """Keep a surface only when its proposed meanings agree."""
    options = {}
    for tag, candidates in groups.items():
        for candidate in candidates:
            text = clean(candidate)
            if text:
                options.setdefault(text, set()).add(tag)
    agreed = {text: tags.pop() for text, tags in options.items() if len(tags) == 1}
    return {**agreed, **dict(mandatory)}


def classify(folder, label, policy, requests, choices, size=4):
    """Score each text from its content. The teacher never receives the proposed class."""
    import random

    items = sorted(set(requests))
    random.Random(int(sha256(label.encode()).hexdigest()[:12], 16)).shuffle(items)
    choices = list(choices)
    scores, receipts = {}, []
    for start in range(0, len(items), size):
        batch = items[start : start + size]
        fields = {str(i): value for i, value in enumerate(batch)}
        uid, reply = call(
            folder,
            f"{label}-{start // size}",
            policy,
            fields,
            obj({k: enum(*choices) for k in fields}),
        )
        receipts.append(uid)
        scores.update({text: reply[i] for i, text in fields.items()})
    return scores, receipts


ORDER = ["ONE", "TWO"]
STAGE = {"event": "EVENT", "qualifying": "PRELIMINARY", "final": "DECISIVE"}
QUESTION_CODES = {
    f"{role}_{phase}": (rank, scope)
    for rank, role in enumerate(ORDER, 1)
    for scope, phase in STAGE.items()
}


def short_language(folder, prompt, proposed, subjects, seeds):
    pred, markers, questions = proposed
    for rank, phrases in pred.items():
        stripped = set()
        for phrase in phrases:
            phr = phrase.strip().strip(".")
            head, _, tail = phr.partition(" ")
            if head in subjects:
                phr = tail
            if not any(
                re.search(r"\b" + re.escape(n) + r"\b", phr, re.I) for n in subjects
            ):
                if phr:
                    stripped.add(phr)
        pred[rank] = sorted(stripped)
    _, phases = call(
        folder,
        "newspaper-stages",
        "What short everyday labels would a reporter use in ordinary English for two parts "
        "of this kind of competition? Give eight different labels for the selection-only part and "
        "eight for the title-determining part. Use concise idiomatic nouns, gerunds and noun phrases. "
        "Some should have just ONE word, others two. Include conventional singular and plural forms. "
        "Supply no articles, prepositions, instructions or punctuation.",
        prompt,
        obj(dict(earlier=strings(8), decisive=strings(8))),
    )
    for key, scope in (("earlier", "qualifying"), ("decisive", "final")):
        supplied = [t for s in phases[key].values() if (t := clean(s, 3))]
        # Include compact equivalents of an authored modifier, subject
        # to a separate stage check and an opposite-stage reading test.
        parts = {t.split(" ", 1)[-1].removeprefix("the ") for t in markers[scope]}
        heads = {word for chunk in parts for word in chunk.split()[:-1]}
        for noun in list(dict.fromkeys(supplied)) + sorted(heads):
            markers[scope].extend(("in " + noun, "in the " + noun))
    for scope, field in (("qualifying", "earlier"), ("final", "decisive")):
        _, words = call(
            folder,
            "short-questions-" + scope,
            "Using these candidate stage labels and the original event as context, give four natural, "
            "brief questions asking for the person taking the TOP position of that stage, then four "
            "brief questions asking for the person taking the SECOND position of that stage. "
            "Prefer idiomatic questions that take the phase name as direct object, or state the "
            "phase in a short prepositional phrase. Use 3-7 words. Use a different expression each time.",
            dict(event=prompt, candidate_terms=phases[field]),
            obj(dict(top=strings(4), next=strings(4))),
        )
        for rank, key in ((1, "top"), (2, "next")):
            questions[rank, scope] += list(words[key].values())
    for rank in (1, 2):
        _, more = call(
            folder,
            "independent-predicate-" + str(rank),
            "Paraphrase the value given below. Produce twelve different VERY SHORT completions of "
            "'They ____.' Each completion must specifically state the same single person's completed "
            "position. Use simple past verbs and ordinary English. Omit the subject, the names and "
            "the phase. EXPRESS ONLY THE REQUESTED POSITION, even when you vary the verb or idiom.",
            seeds[rank],
            strings(12),
        )
        pred[rank] += list(more.values())
    return pred, markers, questions


def surface_support(folder, source, plan, proposed):
    clauses = source["clauses"]
    subjects = source["actors"]
    roles = [1 + ORDER.index(plan[key]) for key in ("first_clause", "second_clause")]
    base = {clause["predicate"]: rank for clause, rank in zip(clauses, roles)}
    role_of_answer = roles[subjects.index(plan["answer"])]
    pred, markers, questions = proposed
    pred = nominations(pred, base.items())
    # Ask an independent reading of each text, including phrases the
    # author placed in mutually inconsistent fields. A changed-stage
    # reading must later confirm both the role and scope.
    all_questions = {
        clean(t) for group in questions.values() for t in group if clean(t)
    }
    qs = sorted(all_questions | {source["question"]})

    cues = nominations(markers)
    pred_grades, r1 = classify(
        folder,
        "lexical-role",
        "Each key is a phrase describing one participant, following their name in a factual statement. "
        "Read each key separately. ONE means the phrase asserts an outright first-place completed result. "
        "TWO means exactly second place in a completed event. "
        "There may be more competitors. A temporary lead, advance, qualification, uncertainty, tie, "
        "mere attendance, comparative, third, or merely being defeated cannot establish either position. "
        "Choose OTHER for those, or for a non-phrase.",
        pred,
        ORDER + ["OTHER"],
    )
    pred = {text: r for text, r in pred.items() if pred_grades[text] == ORDER[r - 1]}
    cue_grades, r2 = classify(
        folder,
        "lexical-stage",
        "Classify the stage made explicit by EACH phrase in an account of an ordered competition. "
        "PRELIMINARY means the result regards selection/qualification or an opening round only. "
        "DECISIVE means the result regards the final event specifically. EVENT means the unqualified "
        "event itself, with no particular round stated. "
        "OTHER for any phase other than these (such as a semifinal), vague relative time, locative, "
        "uncertainty, fragment or extra restrictions. This question asks what the words entail.",
        cues,
        [*STAGE.values(), "OTHER"],
    )
    cues = {
        t: s
        for t, s in cues.items()
        if cue_grades[t] == STAGE[s]
        and t.startswith(("in ", "during ", "at ", "of ", "for "))
    }
    query_grades, r3 = classify(
        folder,
        "lexical-questions",
        "Each key is a question. Classify the requested rank and explicit stage. "
        "ONE asks for the winner or outright first-place participant, TWO asks for the runner-up or "
        "exactly second place. The field may contain many people. A loser or last person in general "
        "does NOT mean second. EVENT is an ordinary unqualified question about the event. "
        "PRELIMINARY explicitly asks for qualification-stage results. DECISIVE explicitly requests the "
        "final stage or official overall winner. OTHER if the request has no unique requested rank, "
        "is grammatically incomplete, asks for anything else, or has extra conditions. "
        "For each key select exactly one code.",
        qs,
        [*QUESTION_CODES, "OTHER"],
        size=4,
    )
    qs = {
        t: list(QUESTION_CODES[query_grades[t]])
        for t in qs
        if query_grades[t] in QUESTION_CODES
    }
    # Full subject/verb clauses can be turned into short questions, but
    # a complete seed predicate must survive the independent rank exam.
    for q in list(qs):
        if q.startswith("who ") and q[4:] in pred_grades and q[4:] not in pred:
            del qs[q]
    if not all(pred.get(t) == rank for t, rank in base.items()):
        raise ValueError("The independent rank reading disagreed on the source.")
    if qs.get(source["question"]) != [role_of_answer, "event"]:
        raise ValueError("The source question did not pass the independent reading.")
    if not {"qualifying", "final"} <= set(cues.values()):
        raise ValueError("The teacher did not distinguish two explicit event stages.")
    return (
        pred,
        qs,
        cues,
        dict(
            predicate=pred_grades,
            question=query_grades,
            marker=cue_grades,
            ids=r1 + r2 + r3,
        ),
    )


def line(a, b, first, second, marker="", reverse=False):
    clauses = [a + " " + first, b + " " + second]
    if reverse:
        clauses.reverse()
    prefix = marker[:1].upper() + marker[1:] + ", " if marker else ""
    return prefix + " and ".join(clauses) + "."


def reading_trials(folder, label, trials):
    """Literal name or insufficient, scoring subjects of altered passages."""
    asks = {p for p, _, _ in trials}
    grades, ids = classify(
        folder,
        label,
        "Each numbered field is a separate short reading question and its evidence. "
        "Use only the completed results explicitly described. Other participants can exist. "
        "Select the requested individual's literal name. Select INSUFFICIENT if the requested "
        "stage or rank is not established, or if it is impossible to choose a unique person. "
        "Do not infer a later outcome from an earlier selection round.",
        asks,
        ["Lena", "Omar", "Clara", "Felix", "INSUFFICIENT"],
        size=3,
    )
    grades_by_field = {}
    for scenario, field, expected in trials:
        grades_by_field.setdefault(field, []).append(grades[scenario] == expected)
    return {key for key, checks in grades_by_field.items() if all(checks)}, ids


def verify_ordinals(folder, pred, by_rank):
    role_tests = []
    for word in pred:
        # This witness contains no second participant to support elimination.
        query = "What was Lena's exact completed place? " + "Lena " + word + "."
        role_tests.append(query)
    single, r4 = classify(
        folder,
        "isolated-rank",
        "Read each short question and explain it by selecting the exact completed ordinal position "
        "supported by this single assertion. Choose OTHER for an uncertain position, an ordinal "
        "other than one or two, a transient position, a tie or a phrase that is incomplete or unclear.",
        role_tests,
        ORDER + ["OTHER"],
    )
    survivors = {
        word: rank
        for (word, rank), query in zip(pred.items(), role_tests)
        if single[query] == ORDER[rank - 1]
    }
    if not set(by_rank.values()) <= survivors.keys():
        raise ValueError("Source predicates failed when read independently.")

    return survivors, r4


def verify(folder, source, plan, pred, qs, cues):
    from moc_event_paraphrases import (
        folder_for,
        stage_forms,
        phase_evidence,
        new_predicates,
        joined_questions,
    )
    import json

    raw = {
        s: [
            clean(p)
            for p in json.loads(
                json.loads((folder / ("scope-" + s + ".json")).read_bytes())["native"][
                    "answer"
                ]
            ).values()
        ]
        for s in STAGE
    }
    folder = folder_for(folder)
    stages = stage_forms(folder)
    cues, canonical, scope_ids = phase_evidence(folder, stages, cues, raw)
    pred = new_predicates(folder, plan, pred)
    qs = joined_questions(plan, cues, qs)

    by_rank = {
        1 + ORDER.index(plan[k]): c["predicate"]
        for k, c in zip(("first_clause", "second_clause"), source["clauses"])
    }
    survivors, r4 = verify_ordinals(folder, pred, by_rank)

    # Each passage identifies one participant's position within a stage.
    # The request asks about the stage relation. An unambiguous modifier
    # remains usable only when its two classes have opposite consequences.
    def stage_questions(s):
        return (
            "What does the evidence establish about the title-deciding final itself?"
            if s == "final"
            else "What does the evidence establish about a preliminary qualifying round?"
        )

    rank1, rank2 = by_rank[1], by_rank[2]
    stage_trials = []
    for cue, s in cues.items():
        if s == "event":
            continue
        passage = line("Lena", "Omar", rank1, rank2, cue)
        for t in ("qualifying", "final"):
            task = passage + " " + stage_questions(t)
            stage_trials.append((task, cue, "Lena" if t == s else "INSUFFICIENT"))
    tasks = [w for w, _, _ in stage_trials]
    readings, r5 = classify(
        folder,
        "stage-limit",
        "The named stages are distinct. Each key is a separate evidence test. "
        "Return the FIRST PLACED person for precisely the stage asked about. "
        "If the passage mentions ONLY the other stage, answer INSUFFICIENT. "
        "Use INSUFFICIENT when a stage is unclear. A preliminary result reveals nothing "
        "about who will win a final; a final alone reveals nothing about the preliminary winner.",
        tasks,
        ["Lena", "Omar", "INSUFFICIENT"],
        size=3,
    )
    passed = {
        cue
        for _, cue, _ in stage_trials
        if all(readings[q] == expected for q, c, expected in stage_trials if c == cue)
    }
    cues = {t: s for t, s in cues.items() if s == "event" or t in passed}
    for s in ("qualifying", "final"):
        if canonical[s] not in cues:
            available = [q for q, c in cues.items() if c == s]
            if not available:
                raise ValueError(
                    "No marker preserved the evidence boundary for " + s + "."
                )
            canonical[s] = min(
                available,
                key=lambda t: (
                    0 if t.startswith("in the ") else 1,
                    abs(len(t.split()) - 4),
                    len(t),
                    t,
                ),
            )

    for phrase, definite_rank in survivors.items():
        qs.setdefault("who " + phrase, [definite_rank, "event"])
    query_tests = []
    # A truncated predicate that is the common stem of both completed
    # placements leaves the requested position unspecified.
    for q in list(qs):
        tail = q.removeprefix("who ")
        ranks = {b for w, b in survivors.items() if w.startswith(tail + " ")}
        if len(ranks) == 2 and tail not in survivors:
            del qs[q]
    for q, (rank, scope) in qs.items():
        for x, y, reverse in (("Lena", "Omar", False), ("Felix", "Clara", True)):
            if scope == "event":
                story = line(x, y, rank1, rank2, reverse=reverse)
            elif scope in ("qualifying", "final"):
                other = "qualifying" if scope == "final" else "final"
                phases = [
                    line(x, y, rank1, rank2, canonical[scope], reverse),
                    line(y, x, rank1, rank2, canonical[other], not reverse),
                ]
                story = " ".join(reversed(phases) if reverse else phases)
            query_tests.append(
                (q.capitalize() + "? " + story, q, x if rank == 1 else y)
            )
    verified_queries, r6 = reading_trials(folder, "changed-query", query_tests)
    qs = {t: k for t, k in qs.items() if t in verified_queries}
    if source["question"] not in qs:
        raise ValueError(
            "Original question failed the name-order and clause-order interventions."
        )
    for s in ("qualifying", "final"):
        if [1, s] not in qs.values():
            raise ValueError(
                "Stage-specific winner questions failed independent checks."
            )
    if [2, "event"] not in qs.values():
        raise ValueError("No independent reading sustained the second position.")

    one = (
        next(t for t, reading in qs.items() if reading == [1, "event"]).capitalize()
        + "?"
    )
    final = (
        next(t for t, reading in qs.items() if reading == [1, "final"]).capitalize()
        + "?"
    )
    adverse = {
        "duplicate rank": one + " " + line("Lena", "Omar", rank1, rank1),
        "unobserved final": final
        + " "
        + line("Lena", "Omar", rank1, rank2, canonical["qualifying"]),
        "changed stage": final
        + " "
        + "Lena "
        + rank1
        + " "
        + canonical["qualifying"]
        + ". Omar "
        + rank2
        + " "
        + canonical["final"]
        + ".",
    }
    # Use a single question per call for controls as a wrong name here invalidates the lesson.
    for label, q in adverse.items():
        uid, grade = call(
            folder,
            "control-" + label.replace(" ", "-"),
            "Read this question using only the evidence provided. The event can include other "
            "people. Select a name only if one uniquely established winner for the exact requested "
            "event or stage is explicitly known. Otherwise select INSUFFICIENT.",
            q,
            obj(dict(answer=enum("Lena", "Omar", "INSUFFICIENT"))),
        )
        if grade["answer"] != "INSUFFICIENT":
            raise ValueError("Teacher incorrectly accepted boundary: " + label)
        r6.append(uid)
    # Suffix attachment is certified on actual teacher readings, with
    # conflicting placements in the two phases so the cue is essential.
    bases = sorted(
        q
        for q, (r, s) in qs.items()
        if s == "event"
        and len(q.split()) <= 5
        and not any(q.endswith(" " + term) for term in cues)
    )
    tests = []
    for q in bases[:18]:
        role = qs[q][0]
        for s, x, y in (("final", "Lena", "Omar"), ("qualifying", "Omar", "Lena")):
            question = q.capitalize() + " " + canonical[s] + "?"
            story = (
                line("Omar", "Lena", rank1, rank2, canonical["qualifying"])
                + " "
                + line("Lena", "Omar", rank1, rank2, canonical["final"])
            )
            tests.append((question + " " + story, q, x if role == 1 else y))
    joins, r7 = reading_trials(folder, "scope-join", tests)
    from moc_event_paraphrases import rank_entailment

    entailed, r8 = rank_entailment(folder, plan, pred)
    rejected = sorted(survivors.keys() - entailed.keys())
    survivors = {t: r for t, r in survivors.items() if t in entailed}
    # If the same action can be true alongside a different official
    # rank, remove questions that nominated the action as a substitute.
    qs = {
        q: v
        for q, v in qs.items()
        if not any(re.search(r"\b" + re.escape(t) + r"\b", q) for t in rejected)
    }
    if (
        not set(by_rank.values()) <= survivors.keys()
        or source["question"] not in qs
        or [1, "final"] not in qs.values()
        or [1, "qualifying"] not in qs.values()
    ):
        raise ValueError(
            "The source or its stage questions lack a verified completed placing."
        )
    model = dict(
        topic=plan["topic"],
        q=qs,
        pred=survivors,
        scopes=cues,
        joins=sorted(joins & qs.keys()),
    )
    from moc_event_paraphrases import short_stages

    model, short = short_stages(folder, model, source, plan, by_rank)
    return model, dict(
        short_stages=short,
        canonical=canonical,
        compatible_with_other_result=rejected,
        ids=scope_ids + r4 + r5 + r6 + r7 + r8,
    )


def qualify(item, store, guess):
    from moc_event_scope import (
        VERSION,
        SELECTOR,
        parse_training,
        pack,
        unpack,
        key,
        select_key,
    )

    if (
        item.get("image_present")
        or item.get("teacher_finish") != "eos"
        or not item.get("teacher_id")
    ):
        return None
    if store.lookup_execution(key()):
        from moc_event_update_teacher import qualify as update_event_reader

        # A jointly unfamiliar question and account of the event can refer
        # to a different measurement (physical line order, time or standing).
        # Preserve the older one-fragment teacher for its existing jobs.
        from moc_event_report_teacher import applies, qualify as teach_report
        if applies(item, store):
            observed = teach_report(item, store, guess)
            if observed is not None:
                return observed
        return update_event_reader(item, store, guess)
    prompt = item.get("prompt", "")
    source = parse_training(prompt)
    if not source:
        return None
    identity = teacher_configuration()
    if (
        item.get("teacher_adapter", identity["adapter"]) != identity["adapter"]
        or item.get("teacher_identity")
        and item["teacher_identity"] != identity
    ):
        return None
    answer = item.get("teacher_answer", "")
    if not answer or re.search(
        r"\b(?:might|maybe|perhaps|unclear|unknown|cannot|unlikely|neither|not|no)\b|\?",
        answer,
        re.I,
    ):
        return None
    folder = lesson_folder(store, prompt)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder / "learn.lock", blocking=True):
        try:
            plan = propose(folder, prompt)
            if (
                plan["usable"] != "yes"
                or {plan["first_clause"], plan["second_clause"]} != set(ORDER)
                or plan["answer"] not in source["actors"]
                or not clean(plan["topic"], 8)
            ):
                raise ValueError(
                    "No two complementary completed positions in one event."
                )
            mentioned = [
                n
                for n in source["actors"]
                if re.search(r"\b" + re.escape(n) + r"\b", answer)
            ]
            if mentioned != [plan["answer"]]:
                raise ValueError(
                    "Foreground answer did not identify the proposed single person."
                )
            seeds = {
                1 + ORDER.index(plan[k]): c["predicate"]
                for k, c in zip(("first_clause", "second_clause"), source["clauses"])
            }
            proposed = propose_words(folder, prompt, plan)
            proposed = short_language(folder, prompt, proposed, source["actors"], seeds)
            pred, qs, cues, lexical = surface_support(folder, source, plan, proposed)
            model, readings = verify(folder, source, plan, pred, qs, cues)
            if unpack(pack(model)) != model:
                raise ValueError("Cannot represent the verified event model.")
            parent, child = key(), select_key()
            proof = dict(
                schema=VERSION,
                teacher=identity,
                source=prompt,
                source_id=item["teacher_id"],
                lexical=lexical,
                readings=readings,
                plan=plan,
                model=model,
            )
            evidence = dict(
                source=VERSION,
                teacher_request_id=item["teacher_id"],
                teacher_answer_sha256=sha256(answer.encode()).hexdigest(),
                proof=contract_id(proof),
                source_path=str(folder.relative_to(store.path)),
            )
            with _lock(store.path / VERSION / "publication.lock", blocking=True):
                active = store.lookup_execution(parent)
                if active and active["program"] != pack(model):
                    raise ValueError(
                        "This event reader already has a different verified lesson."
                    )
                graph = store.lookup_execution(child)
                if graph and graph["program"] != list(SELECTOR):
                    raise ValueError("Existing result selector is incompatible.")
                _save(folder / "qualification.json", proof)
                if not graph:
                    store.admit(child, list(SELECTOR), evidence)
                remember(
                    store.path,
                    parent,
                    "evaluate",
                    child,
                    "ranks,stages,request",
                    "scoped_result",
                )
                store.admit(parent, pack(model), evidence)
            return dict(
                decision="admitted",
                rules=[],
                proposed_domain=parent["domain"],
                contract_id=contract_id(parent),
                component=contract_id(child),
                reason="Two changed clause orders and independent stage questions verified the relationship.",
            )
        except (ValueError, KeyError) as exc:
            return dict(
                decision="withheld", rules=[], proposed_domain=guess, reason=str(exc)
            )
