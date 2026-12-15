"""Inspect the event reader and the operations that reconcile placements across stages."""

import zlib

from moc_goods_graph_view import _Projection
from moc_event_scope_view import BASIS, RANK, SCOPE, describe_facts


def decode_component(contract, program):
    from moc_event_scope import SELECTOR, key, select_key, unpack

    view = _Projection()
    if contract.get("policy") == "event-language.v1":
        from moc_context_links import contract_id
        from moc_event_updates import unpack_delta
        if (contract.get("domain") != "event_scope" or contract.get("operation") != "extend_language"
                or contract.get("data") != contract_id(program)):
            raise ValueError("The language record does not match its content digest.")
        delta = unpack_delta(program)
        forms = []
        for bank, items in delta.items():
            for phrase in sorted(items):
                if bank == "q":
                    rank, scope = items[phrase]
                    purpose = f"Request {RANK[rank].lower()} in {SCOPE[scope].lower()}."
                elif bank == "pred":
                    purpose = RANK[items[phrase]]
                elif bank in ("question_forms", "placing_forms"):
                    rank, stage, basis, *dependency = items[phrase]
                    purpose = " · ".join((RANK[rank], SCOPE[stage], BASIS[basis]))
                    if dependency and dependency[0] != "none":
                        purpose += " · Uses the " + ("previous placing" if dependency[0] == "previous" else "surrounding stage")
                elif bank == "frame_forms":
                    stage, basis = items[phrase]
                    purpose = SCOPE[stage] + " · " + BASIS.get(basis, "Any measure")
                elif bank == "scopes":
                    purpose = SCOPE[items[phrase]]
                else:
                    purpose = "Question stem accepts a separately validated stage."
                view.node("input", bank, phrase, purpose)
                forms.append((bank, phrase))
        if not forms:
            raise ValueError("There are no verified language forms in this record.")
        output = view.node("output", "bind", "Bind accepted wording", "Supply the verified interpretation to the placing reader.")
        for index in range(len(forms)):
            view.edge(index, output, "operand", "Verified wording")
        return dict(kind="event_language", title="Wording · " + forms[0][1],
                    summary=f"{len(forms)} verified surface forms for the existing reader.",
                    delta=delta, forms=forms, nodes=view.nodes, edges=view.edges)
    if contract == select_key() and tuple(program) == SELECTOR:
        view.node(
            "operation",
            "group-by-stage",
            "Group by stage",
            "Associate each recorded position with its event stage.",
        )
        view.node(
            "operation",
            "check-ranks",
            "Check placings",
            "Check the people and their positions in that stage.",
        )
        view.node(
            "output",
            "select-rank",
            "Resolve result",
            "Select the requested placing or report the stage the evidence establishes.",
        )
        view.edge(0, 1, "operand", "Grouped placings")
        view.edge(1, 2, "operand", "Verified placings")
        return dict(
            kind="event_resolver",
            title="Resolve event placings",
            summary="Three ordered operations combine the participants’ placings with the requested stage.",
            nodes=view.nodes,
            edges=view.edges,
        )
    if contract != key():
        raise ValueError("Unrecognized event-order procedure.")
    try:
        model = unpack(program)
        questions, predicates, scopes = model["q"], model["pred"], model["scopes"]
        query_lines = [
            f"{word}   ·   {RANK[rank]}, {SCOPE[scope]}"
            for word, (rank, scope) in sorted(questions.items())
        ]
        if model.get("joins"):
            query_lines += [
                "",
                "Question forms validated with an explicit stage",
                *sorted(model["joins"]),
            ]
        position_lines = [
            f"{word}   ·   {RANK[rank]}" for word, rank in sorted(predicates.items())
        ]
        scope_lines = [
            f"{word}   ·   {SCOPE[scope]}" for word, scope in sorted(scopes.items())
        ]
    except (TypeError, ValueError, IndexError, KeyError, zlib.error) as exc:
        raise ValueError("Unreadable event-order bindings.") from exc
    view.node("input", "question", "Requested result", "\n".join(query_lines))
    view.node("input", "placement", "Position phrases", "\n".join(position_lines))
    view.node("input", "scope", "Event stage", "\n".join(scope_lines))
    view.node(
        "output",
        "bind",
        "Named placings",
        "Bind each person to a position and preserve the source words that identify the stage.",
    )
    for i, name in enumerate(("Question", "Placings", "Stage markers")):
        view.edge(i, 3, "operand", name)
    return dict(
        kind="event_reader",
        title="Read event evidence",
        model=model,
        summary=f"{len(questions)} accepted questions, {len(predicates)} position phrases and {len(scopes)} stage markers.",
        nodes=view.nodes,
        edges=view.edges,
    )


def mark_execution(lesson, prompt, evidence):
    from moc_race_native_store import replay_recorded

    graph = lesson.view.full_projection
    ids = [evidence.get(key) for key in ("reader_contract_id", "graph_contract_id")]
    nodes = [graph.nodes.get(x) for x in ids]
    if any(node is None or node.record is None for node in nodes):
        return
    reader, resolver = (node.record for node in nodes)
    model = reader.decoded or {}
    if (
        model.get("kind") != "event_reader"
        or (resolver.decoded or {}).get("kind") != "event_resolver"
    ):
        return
    from moc_context_links import contract_id
    from moc_event_updates import ROLE, INPUT, OUTPUT
    programs = [("", reader.program)]
    active = evidence.get("active_language_extensions", [])
    used = evidence.get("used_language_extensions", [])
    used_forms = evidence.get("used_language_forms", {})
    if not set(used).issubset(active) or not set(used_forms).issubset(used):
        return
    highlights = []
    for ext_id in active:
        node = graph.nodes.get(ext_id)
        if node is None or node.record is None:
            return
        extension = node.record
        data = extension.decoded or {}
        if data.get("kind") != "event_language" or extension.contract.get("base") != contract_id(reader.program):
            return
        links = [identifier for identifier, link in graph.dendrites.items()
                 if (link.sender, link.receiver, link.link.role, link.link.input_type, link.link.output_type)
                 == (reader.key, ext_id, ROLE, INPUT, OUTPUT)]
        if len(links) != 1:
            return
        programs.append((ext_id, extension.program))
        if ext_id in used:
            entries = [(bank, word) for bank, words in used_forms.get(ext_id, {}).items() for word in words]
            if any(form not in data["forms"] for form in entries):
                return
            steps = [data["forms"].index(form) for form in entries]
            highlights.append((extension, links[0], steps, [word for _, word in entries]))
    try:
        replay = replay_recorded(programs, prompt)
    except (ValueError, OSError):
        return
    if not replay or any(replay.get(k) != evidence[k] for k in (
        "outcome", "requested_scope", "observed_scope", "requested_basis", "observed_basis",
        "selected_span", "value", "answer"
    ) if k in evidence):
        return
    # Earlier archive versions omit measurement basis. Validate every field they did record.
    expected = evidence.get("facts", [])
    actual = replay.get("facts", [])
    if len(expected) != len(actual) or any(
        any(row.get(k) != value for k, value in ref.items() if k in (
            "actor", "span", "rank", "scope", "basis", "evidence_span", "predicate"))
        for row, ref in zip(actual, expected)
    ):
        return
    links = [
        (identifier, link)
        for identifier, link in graph.dendrites.items()
        if (link.sender, link.receiver, link.link.role)
        == (reader.key, resolver.key, "evaluate")
    ]
    if len(links) != 1:
        return
    for record in (reader, resolver):
        lesson.lit.add(record.key)
        lesson.lit.update(f"{record.key}/{i}" for i in range(record.step_count))
    for extension, edge_id, steps, words in highlights:
        lesson.lit.add(extension.key)
        lesson.lit.add(f"{extension.key}/{extension.step_count - 1}")
        lesson.lit.update(f"{extension.key}/{step}" for step in steps)
        lesson.transfers[edge_id] = dict(value="Learned wording", adapter=" · ".join(words))
    fields = describe_facts(evidence, prompt)
    text = "\n".join(name + "    " + details for name, details in fields)
    count = len(fields)
    stage = SCOPE[evidence["observed_scope"]]
    value = f"{count} " + ("placing" if count == 1 else "placings") + " · " + stage
    lesson.transfers[links[0][0]] = dict(
        value=value,
        adapter=text
        + "\nRequested "
        + RANK[evidence["requested_rank"]].lower()
        + " · "
        + SCOPE[evidence["requested_scope"]],
    )
