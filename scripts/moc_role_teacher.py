"""Elicit cross-checked, two-argument text relationships from the connected teacher."""

from hashlib import sha256
import json
import re

from moc_connected_teacher import teacher_configuration, valid_meter, request_teacher
from moc_context_links import contract_id
from moc_router_cycle import _lock, _save
from moc_count_guard_language import obj, STRING

VERSION = "actor-projection.v1"


def call(folder, name, system, data, schema):
    from moc_ram_guard import require_headroom

    user = json.dumps(data, ensure_ascii=False)
    file = folder / (name + ".json")
    if file.is_file():
        saved = json.loads(file.read_bytes())
        if (saved["system"], saved["user"], saved["schema"]) != (system, user, schema):
            raise ValueError("Changed actor-relationship exercise.")
        n = saved["native"]
    else:
        require_headroom()
        n = request_teacher(
            [dict(role="system", content=system), dict(role="user", content=user)],
            response_schema=schema,
            max_tokens=690,
        )
        _save(file, dict(native=n, system=system, user=user, schema=schema))
    if not (
        n.get("finish_reason") == "eos"
        and n.get("id")
        and valid_meter(n)
        and n.get("teacher_identity") == teacher_configuration()
    ):
        raise ValueError("Incomplete or wrong actor-relationship teacher.")
    return n["id"], json.loads(n["answer"])


def directory(store, q):
    return (
        store.path
        / VERSION
        / contract_id(teacher_configuration())
        / sha256(q.encode()).hexdigest()
    )


def propose(folder, prompt):
    return call(
        folder,
        "relation",
        "Find the relation evidenced by this single sentence. It must define exactly two different people in distinct roles. "
        "Use a short topic name without human names. Which person's name answers the question? "
        "What is the SHORTEST question about the SAME explicit event that asks for the OTHER person, "
        "without naming any person? Use the two role names as given. If the entire question cannot be "
        "answered unambiguously with a single literal person's name, give NONE.",
        prompt,
        obj(dict(topic=STRING, answer=STRING, other_question=STRING)),
    )


def author(folder, qs, sentence):
    target = obj({str(i): STRING for i in range(9)})
    candidates = []
    for i, q in enumerate(qs):
        _, returns = call(
            folder,
            "questions-" + str(i),
            "Paraphrase the question in nine different ways. Preserve the precise meaning. "
            "Use short English WH questions. Use common verbs and then role nouns. Mix formal and informal wording. "
            "Ask no explanation. Name no person. Do not answer the question.",
            q,
            target,
        )
        candidates += list(returns.values())
    events = []
    for i, order in enumerate(
        (
            "Keep the order in which the people appear.",
            "Mention the second person FIRST and the first person SECOND (passive or converse verbs).",
        )
    ):
        _, returns = call(
            folder,
            "events-" + str(i),
            "Give nine short paraphrases of the sentence with two names. Use different common verbs, idioms and sentence structures. "
            "Use the two exact names once each. Preserve the roles of the two people and which completed event occurred. "
            + order,
            sentence,
            target,
        )
        events += list(returns.values())
    return candidates, events


def expand(folder, prompt, other):
    def fields(n):
        return obj({str(i): STRING for i in range(n)})

    qs = {}
    for i, q in enumerate((prompt.splitlines()[0], other)):
        _, drafts = call(
            folder,
            "style-" + str(i),
            "Write twelve diverse, brief, natural ways to ask for this exact same person's role in the situation. "
            "Use very common verbs in the first four, and several role NOUNS in the rest. "
            "Begin some with 'Which person'. Name no specific people. Don't add roles or objects. "
            "Focus on the requested result, and don't refer to the original question.",
            dict(goal=q, event=prompt.splitlines()[-1]),
            fields(12),
        )
        qs.update({v: i for v in drafts.values()})
    _, drafts = call(
        folder,
        "minimal",
        "Write twelve new, natural sentences of this event type using common short verbs. "
        "Use Zoe and Ivan exactly once and keep any object. Express a DEFINITE completed event. "
        "Mix active and passive, including conversational English. Either person can play either role.",
        prompt.splitlines()[-1],
        fields(12),
    )
    _, vocab = call(
        folder,
        "witnesses",
        "Name the two ROLES involved in the event, in question order. Then suggest eight single past tense verbs "
        "for this event that unambiguously imply the completed result. Exclude vague actions and any word "
        "which could describe only an attempt or degree of progress. Keep to common verbs and their passives.",
        dict(event=prompt.splitlines()[-1], questions=[prompt.splitlines()[0], other]),
        obj(dict(first=STRING, second=STRING, verbs=fields(8))),
    )
    return qs, list(drafts.values()), vocab


def labels(folder, prompt, other):
    def items(n):
        return obj({str(i): STRING for i in range(n)})

    noms = []
    for i, q in enumerate((prompt.splitlines()[0], other)):
        _, lex = call(
            folder,
            "lex-" + str(i),
            "Name the type of PERSON this question asks for. "
            "Supply four different singular role nouns for that person. Then give eight common, "
            "simple past verb phrases synonymous with that person's exact role in the completed "
            "event. Use phrases of just one or two words. Do NOT include pronouns, objects or names.",
            q,
            obj(dict(nouns=items(4), verbs=items(8))),
        )
        noms.append(lex)
    _, items1 = call(
        folder,
        "core-pairs",
        "I need common short English ways to state this kind of result. Use two names in each sentence. "
        "Alternate between the two perspectives of this relation. "
        "Lead with a different verb (past, active, passive, dative) in every sentence. "
        "The first person named may fill either role. No other details.",
        prompt.splitlines()[-1],
        items(10),
    )
    return noms, list(items1.values())


def core(folder, prompt, other):
    values = obj({str(i): STRING for i in range(8)})
    names = []
    for i, q in enumerate((prompt.splitlines()[0], other)):
        _, a = call(
            folder,
            "roles-" + str(i),
            "Identify the role sought by this question, never a real individual's name. "
            "Return EIGHT simple alternative questions about the same role, preferably using "
            "different single NOUNS for the role. Preserve the context. Do not answer the question.",
            q,
            values,
        )
        names.extend(a.values())
    _, v = call(
        folder,
        "decisive",
        "Look only at the event kind. For each expression give one COMMON past-tense verb, "
        "equivalent to the relationship in this sentence or its inverse. "
        "Use verbs for a COMPLETE, DECISIVE outcome. Give only a single word each time.",
        prompt.splitlines()[-1],
        values,
    )
    return names, set(w.strip().lower() for w in v.values())


def collect(folder, prompt):
    from moc_role_projection import normalized, parse
    from moc_role_language import collect as language

    f = parse(prompt)
    question, source = prompt.split("?", 1)
    base = question.strip() + "?"
    uid, plan = propose(folder, prompt)
    q = plan["other_question"]
    if (
        plan["answer"] not in f["actors"]
        or not parse(q + " " + source.strip())
        or not plan["topic"]
    ):
        raise ValueError("Teacher did not ground two distinct named roles.")
    anchors = [f["question"], normalized(q.rstrip("?"))]
    if (
        anchors[0] == anchors[1]
        or len(plan["topic"]) > 48
        or not re.fullmatch(r"[A-Za-z ]+", plan["topic"])
    ):
        raise ValueError("Non-distinguishing teacher proposal.")
    standard = base + "\n" + source.strip()
    qs, events = author(folder, (base, q), source.strip())
    styles, shorts, ignored = expand(folder, standard, q)
    lex, verbs = labels(folder, standard, q)
    nouns, decisive = core(folder, standard, q)
    qbank, ebank, witnesses = language(
        prompt,
        [*qs, *styles, *nouns],
        [*events, *shorts, *verbs],
        anchors,
        lex,
        decisive,
    )
    return dict(
        qbank=qbank,
        ebank=ebank,
        witnesses=witnesses,
        plan=plan,
        uid=uid,
        anchors=anchors,
    )


def test(folder, tag, examples):
    """Name assignments and query order change between batches."""
    import random
    from moc_role_projection import emit

    roster = [
        ("Olivia", "Noah"),
        ("Noah", "Olivia"),
        ("Ben", "Rosa"),
        ("Rosa", "Ben"),
        ("Ryan", "Alice"),
        ("Alice", "Ryan"),
        ("Grace", "Omar"),
        ("Omar", "Grace"),
    ]
    ordered = sorted(examples)
    random.Random(101).shuffle(ordered)
    records = []
    for start in range(0, len(ordered), 4):
        queries, scopes, refs = {}, {}, {}
        for i, (q, e, fold) in enumerate(ordered[start : start + 4]):
            token, stride = (
                str(i),
                int(sha256((q + e).encode()).hexdigest()[:4], 16) % 4,
            )
            pair = roster[(stride * 2 + fold) % 8]
            refs[token] = (q, e, pair)
            queries[token] = emit(e, pair) + " " + q.capitalize() + "?"
            scopes[token] = {"type": "string", "enum": sorted((*pair, "UNCLEAR"))}
        uid, result = call(
            folder,
            tag + "-" + str(start // 4),
            "Each key contains a separate short reading test. Answer each question from its own sentence only. "
            "Return exactly the name the question asks for. Return UNCLEAR if any part of the request "
            "cannot be answered solely and unambiguously from that sentence.",
            queries,
            obj(scopes),
        )
        for name, (q, e, pair) in refs.items():
            answer = result[name]
            idx = pair.index(answer) if answer in pair else None
            records.append(dict(q=q, e=e, actors=pair, index=idx, uid=uid))
    return records


def assign(anchors, readings, events, source):
    from collections import defaultdict

    evidence = defaultdict(list)
    for r in readings:
        evidence[r["q"], r["e"]].append(r["index"])
    acts = {}
    for e in events:
        p, q = [evidence[i, e] for i in anchors]
        if (
            len(p) == 2
            and len(q) == 2
            and p[0] == p[1]
            and q[0] == q[1]
            and {p[0], q[0]} == {0, 1}
        ):
            acts[e] = int(p[0] != source)
    return acts


def exam_events(folder, prompt, bank):
    from moc_role_projection import parse

    acts = bank["ebank"]
    q = bank["anchors"]
    examples = [(x, e, f) for x in q for e in acts for f in range(2)]
    measured = test(folder, "events-trial", examples)
    y = parse(prompt)["actors"].index(bank["plan"]["answer"])
    return assign(q, measured, acts, y), measured


def exam_queries(folder, bank, events):
    import itertools

    root = bank["ebank"][0]
    if events.get(root) != 0 or 1 not in events.values():
        raise ValueError("Teacher did not verify the observed event and its converse.")
    opposite = next(e for e, b in events.items() if b)
    panels = list(itertools.product(bank["qbank"][2:], [root, opposite], range(2)))
    return test(folder, "query-trial", panels)


def infer_table(anchors, events, rows):
    """Enumerate all Boolean tables. Unknown evidence is never imputed."""
    from moc_role_projection import choose

    spaces = set(range(16))
    for r in rows:
        if r["e"] not in events:
            continue
        a, b = anchors.index(r["q"]), events[r["e"]]
        spaces = {t for t in spaces if choose(t, a, b) == r["index"]}
    if len(spaces) != 1 or not spaces <= {6, 9}:
        raise ValueError("Not a reversible two-role relation.")
    return spaces.pop()


def compile_bank(prompt, bank, answers, other):
    from moc_role_projection import parse, choose, pack, unpack
    from moc_role_language import induce_aliases, sound_question

    f = parse(prompt)
    source = f["actors"].index(bank["plan"]["answer"])
    anchors = bank["anchors"]
    events = assign(anchors, answers, bank["ebank"], source)
    if events.get(f["event"]) != 0 or 1 not in events.values():
        raise ValueError("No verified converse to this relation.")
    table = infer_table(anchors, events, answers)
    questions = {q: i for i, q in enumerate(anchors)}
    for question in bank["qbank"][2:]:
        if not sound_question(question, bank["witnesses"]):
            continue
        readings = [e for e in other if e["q"] == question]
        if len(readings) != 4 or {events[r["e"]] for r in readings} != {0, 1}:
            continue
        votes = [
            v
            for v in range(2)
            if all(choose(table, v, events[r["e"]]) == r["index"] for r in readings)
        ]
        if len(votes) == 1:
            questions[question] = votes[0]
    from moc_role_language import typed_contrasts

    questions, events = typed_contrasts(anchors, f["event"], questions, events)
    hints, proof = induce_aliases(questions, events)
    data = dict(
        q=questions,
        e=events,
        topic=bank["plan"]["topic"],
        table=table,
        anchors=anchors,
        transform=hints,
        veto_e=sorted(set(bank["ebank"]) - events.keys()),
        veto_q=sorted(set(bank["qbank"]) - questions.keys()),
    )
    assert unpack(pack(data)) == data
    return data, proof


def named_answer(item, f):
    """The foreground answer must isolate the literal actor."""
    text = item.get("teacher_answer", "")
    if re.search(
        r"\b(?:unknown|unclear|no|not|maybe|probably|cannot|either|neither|unless|if)\b|\?",
        text,
        re.I,
    ):
        return None
    found = [name for name in f["actors"] if re.search(rf"\b{name}\b", text)]
    if len(found) == 1:
        return found[0]
    # A full-sentence echo may name both people. It isolates the subject
    # only when the question repeats the literal predicate up to a
    # preposition. Independent swapped-name exercises must still agree.
    from moc_role_projection import emit, normalized

    q = f["question"]
    if (
        len(found) == 2
        and q.startswith("who ")
        and normalized(text) == normalized(emit(f["event"], f["actors"]))
        and f["event"].startswith("@0 " + q[4:] + " ")
    ):
        return f["actors"][0]
    return None


def reserve(store, data):
    from moc_role_projection import readers, read_field, LIMIT

    # Overlap in only one side is legal, but never silently reassign
    # an already reachable question/evidence pair to a different topic.
    slot = 0
    for i, old in readers(store):

        def intersect(k):
            return any(read_field(old, k, v) for v in data[k]) or any(
                read_field(data, k, v) for v in old[k]
            )

        if intersect("q") and intersect("e"):
            if (
                data.get("parent") != old.get("parent", i)
                or data["table"] != old["table"]
            ):
                raise ValueError("Would overlap an earlier relationship.")
            for left, right in ((old, data), (data, old)):
                for k in ("q", "e"):
                    if any(
                        v in right.get("veto_" + k, [])
                        or ((match := read_field(right, k, v)) and match[0] != b)
                        for v, b in left[k].items()
                    ):
                        raise ValueError("Would override an earlier relationship.")
        slot = i + 1
    if slot >= LIMIT:
        raise ValueError("Relation bank is full.")
    return slot


def publish(folder, item, store, data, proof):
    from moc_role_projection import reader_key, graph_key, pack
    from moc_context_links import remember

    table = data["table"]
    proof.update(
        teacher=teacher_configuration(),
        source_id=item["teacher_id"],
        source_answer_sha256=sha256(item["teacher_answer"].encode()).hexdigest(),
        data=data,
    )
    evidence = dict(
        source=VERSION,
        teacher_request_id=item["teacher_id"],
        teacher_answer_sha256=proof["source_answer_sha256"],
        proof=contract_id(proof),
        source_path=str(folder.relative_to(store.path)),
    )
    with _lock(store.path / VERSION / "publication.lock", blocking=True):
        slot = reserve(store, data)
        key, graph = reader_key(slot), graph_key(table)
        program = [VERSION, f"{table:02x}"]
        prior = store.lookup_execution(graph)
        if prior and prior["program"] != program:
            raise ValueError("Incompatible existing actor projection.")
        _save(folder / "qualification.json", proof)
        if not prior:
            store.admit(graph, program, evidence)
        remember(store.path, key, "evaluate", graph, "role,orientation", "span")
        store.admit(key, pack(data), evidence)
        return dict(
            decision="admitted",
            rules=[],
            proposed_domain="text_relation",
            contract_id=contract_id(key),
            component=contract_id(graph),
            questions=len(data["q"]),
            events=len(data["e"]),
            reason="Learned a named relationship and checked both requests and both mention orders.",
        )


def qualify(item, store, guess):
    from moc_role_projection import parse, infer

    prompt = item.get("prompt", "")
    if (
        item.get("image_present")
        or item.get("teacher_finish") != "eos"
        or not item.get("teacher_id")
    ):
        return None
    f = parse(prompt)
    if (
        not f
        or not ({"who", "whom", "which"} & set(f["question"].split()))
        or not named_answer(item, f)
        or infer(prompt, store)
    ):
        return None
    conf = teacher_configuration()
    if item.get("teacher_adapter", conf["adapter"]) != conf["adapter"] or (
        item.get("teacher_identity") and item["teacher_identity"] != conf
    ):
        return None
    folder = directory(store, prompt)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder / "learn.lock", blocking=True):
        try:
            from moc_role_bridge import bridge

            joined = bridge(folder, item, store, f)
            if joined is not None:
                return joined
            bank = collect(folder, prompt)
            if bank["plan"]["answer"] != named_answer(item, f):
                raise ValueError(
                    "The visible answer does not identify the proposed role."
                )
            events, primary = exam_events(folder, prompt, bank)
            side = exam_queries(folder, bank, events)
            data, aliases = compile_bank(prompt, bank, primary, side)
            proof = dict(
                source=prompt,
                bank=bank,
                outcomes=primary,
                queries=side,
                aliases=aliases,
            )
            from moc_role_isolation import examine

            trials, restored = examine(folder, data)
            if trials:
                proof["single_question_readings"] = trials
            if restored:
                from moc_role_projection import unpack, pack

                data["isolated"] = restored
                unpack(pack(data))
            return publish(folder, item, store, data, proof)
        except (ValueError, KeyError) as exc:
            return dict(
                decision="withheld", rules=[], proposed_domain=guess, reason=str(exc)
            )
