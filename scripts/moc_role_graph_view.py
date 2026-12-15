"""Read-only visual interpretation of the learned two-actor selection table."""

import re
import zlib

from moc_goods_graph_view import _Projection

POLICY = "actor-projection.v1"


def _ordinal(index):
    return ("first", "second")[index]


def _patterns(clauses, label):
    lines = []
    for bit in (0, 1):
        terms = sorted(phrase for phrase, value in clauses.items() if value == bit)
        examples = "\n".join(
            p.replace("@0", "[first]").replace("@1", "[second]") for p in terms[:8]
        )
        if len(terms) > 8:
            examples += f"\n… plus {len(terms) - 8} more"
        lines.append(f"{label}{bit} · {len(terms)} learned forms\n{examples}")
    return "\n\n".join(lines)


def _table_text(table):
    return "\n".join(
        f"Q{q}, E{e}   →   {_ordinal((table >> (2 * q + e)) & 1)} name"
        for q in (0, 1)
        for e in (0, 1)
    )


def _reader(program):
    from moc_role_projection import unpack

    try:
        model = unpack(program)
        table = model["table"]
        if type(table) is not int or not 0 <= table < 16:
            raise ValueError("The table value must fit four bits.")
        topic = str(model["topic"]).replace("_", " ")
        q, e = model["q"], model["e"]
        if not q or not e or not topic:
            raise ValueError("Incomplete text relationship.")
        q_detail = _patterns(q, "Q")
        e_detail = _patterns(e, "E")
        for phrase, item in model.get("isolated", {}).items():
            mapped = (phrase + "  →  " + item["equivalent"])
            mapped = mapped.replace("@0", "[first]").replace("@1", "[second]")
            e_detail += "\n\nChecked one question at a time\n" + mapped
            if item["extra"]:
                e_detail += "\nExtra questions here only\n" + "\n".join(item["extra"])

    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        zlib.error,
        RecursionError,
        AttributeError,
    ) as exc:
        raise ValueError(
            "The recorded question or evidence rules could not be read."
        ) from exc
    view = _Projection()
    view.node(
        "input",
        "read_question",
        "Question",
        "The complete question selects a question code.\n\n" + q_detail,
    )
    view.node(
        "input",
        "read_event",
        "Evidence",
        "The evidence selects an event code.\n\n" + e_detail,
    )
    view.node(
        "input",
        "read_actors",
        "Two names",
        "Keep both names in order of appearance and record their character ranges in the original prompt.",
    )
    target = view.node(
        "operation",
        "bind",
        "Bind roles",
        "Send the two learned codes and the two original name spans to the selection procedure.",
    )
    for i, label in enumerate(("Question code", "Event code", "Name spans")):
        view.edge(i, target, "operand", label)
    note = (
        f" This lesson inherits the table and question meanings from reader {model['parent']}. "
        "It requires the original reader and its matching fingerprint."
        if "parent" in model
        else " This lesson established the topic’s original question meanings."
    )
    return dict(
        kind="role_reader",
        title=topic[:34].capitalize() + " · reader",
        summary=f"Reads {len(q)} question forms and {len(e)} event forms about {topic}. "
        "The codes 0 and 1 are local to this reader. Choose Question or Evidence for examples. "
        f"The reader also stores {len(model.get('transform', ()))} accepted substitutions. "
        "The diagram shows how the compressed field is used." + note,
        model=model,
        table=table,
        nodes=view.nodes,
        edges=view.edges,
    )


def _selector(data):
    if not re.fullmatch("0[a-fA-F0-9]", data):
        raise ValueError("Invalid name-selection table.")
    table = int(data, 16)
    view = _Projection()
    view.node(
        "input",
        "codes",
        "Question + event",
        "One bit for the question, one for the event.",
    )
    view.node("operation", "lookup", "Choose name", _table_text(table), offset=0)
    view.node(
        "input",
        "spans",
        "Original names",
        "The names and positions refer to this request.",
    )
    view.node(
        "output",
        "select_span",
        "Exact answer",
        "Copy the selected name from the prompt. Positions start at zero and exclude the endpoint.",
    )
    view.edge(0, 1, "operand", "Choose table entry")
    view.edge(1, 3, "operand", "First or second")
    view.edge(2, 3, "operand", "Original text")
    return dict(
        kind="role_selector",
        title=f"Select a name · {table:02X}",
        summary="One byte contains the four learned decisions. The surrounding inputs and result are shown for inspection.\n\n"
        + _table_text(table),
        code_bytes=1,
        table=table,
        nodes=view.nodes,
        edges=view.edges,
    )


def decode_component(contract, program):
    if (
        len(program) != 2
        or program[0] != POLICY
        or contract.get("domain") != "text_relation"
    ):
        raise ValueError("Unsupported name-selection record.")
    if contract.get("operation") == "read_event":
        decoded = _reader(program)
        decoded["title"] += " " + str(contract.get("part"))
        return decoded
    if contract.get("operation") == "select_actor":
        decoded = _selector(program[1])
        if decoded["table"] not in (6, 9) or contract.get("table") != decoded["table"]:
            raise ValueError("The selected table does not agree with the contract.")
        return decoded
    raise ValueError("Unrecognized name-selection operation.")


def explain(fields):
    """Render only the actual input spans and role codes recorded by the harness."""
    try:
        index, q, e = (fields[name] for name in ("index", "question_bit", "event_bit"))
        if any(type(x) is not int or x not in (0, 1) for x in (index, q, e)):
            return []
        actors, spans = fields["actors"], fields["spans"]
        if len(actors) != 2 or len(spans) != 2:
            return []
        if fields["answer"] != actors[index] or tuple(fields["span"]) != tuple(
            spans[index]
        ):
            return []
        locations = "\n".join(
            f"{_ordinal(i).capitalize()}    {name}    [{a}, {b})"
            for i, (name, (a, b)) in enumerate(zip(actors, spans, strict=True))
        )
        a, b = spans[index]
        sections = [
            ("Selected text", f"Q{q}, E{e} → {_ordinal(index)} name → {fields['answer']} at [{a}, {b})"),
            ("Context", str(fields["topic"]).replace("_", " ").capitalize()),
            ("Question", f"Q{q}    {fields['question']}"),
            (
                "Event",
                f"E{e}    "
                + fields["event"].replace("@0", "[first]").replace("@1", "[second]"),
            ),
            (
                "Names in text order",
                locations + "\nIndices start at zero. The endpoint is excluded.",
            ),
        ]
        if "parent" in fields and fields["parent"] != fields.get("slot"):
            sections.append(
                ("Wording learned later",
                 f"Reader {fields['slot']} extends reader {fields['parent']} and calls the same selection table.")
            )
        if fields.get("isolated_review"):
            sections.append(
                ("Single-question recheck",
                 "Inkling confirmed this alternate wording with one question at a time. "
                 "Any further description of the event must still match the full learned form.")
            )
        for key in ("question", "event"):
            original, alternate = fields[key], fields.get("matched_" + key)
            if alternate and original != alternate:
                sections.append(
                    (
                        "Learned equivalent " + key,
                        alternate.replace("@0", "[first]").replace("@1", "[second]"),
                    )
                )
        return sections
    except (TypeError, KeyError, IndexError, ValueError, AttributeError):
        return []


def mark_execution(lesson, fields):
    """Highlight the observed reader and exact registered link only when both still agree."""
    details = explain(fields)
    if not details:
        return
    a, b = fields.get("reader_contract_id"), fields.get("graph_contract_id")
    graph = lesson.view.full_projection
    parent, child = graph.nodes.get(a), graph.nodes.get(b)
    if not parent or not child or not parent.record or not child.record:
        return
    reader, selector = parent.record.decoded or {}, child.record.decoded or {}
    from moc_role_projection import contract_id, isolated_fields, read_field, reader_key
    from hashlib import sha256

    q, e = fields["question_bit"], fields["event_bit"]
    if (
        reader.get("kind") != "role_reader"
        or selector.get("kind") != "role_selector"
        or reader.get("table") != selector.get("table")
        or (selector["table"] >> (2 * q + e)) & 1 != fields["index"]
    ):
        return
    model = reader["model"]
    base = model
    if "parent" in model:
        anchor = graph.nodes.get(contract_id(reader_key(model["parent"])))
        if not anchor or not anchor.record or not anchor.record.decoded:
            return
        digest = sha256(anchor.record.program[1].encode()).hexdigest()
        if model.get("fingerprint") != digest:
            return
        base = anchor.record.decoded["model"]
    question, event = fields["question"], fields["event"]
    if fields.get("isolated_review"):
        q_actual, e_actual = isolated_fields(base.get("isolated", {}), model, question, event)
    else:
        q_actual = read_field(model, "q", question)
        e_actual = read_field(model, "e", event)
    if (q_actual != (q, fields.get("matched_question", question))
            or e_actual != (e, fields.get("matched_event", event))):
        return
    for record in (parent.record, child.record):
        lesson.lit.add(record.key)
        lesson.lit.update(f"{record.key}/{i}" for i in range(record.step_count))
    for cid, link in graph.dendrites.items():
        if (link.sender, link.receiver, link.link.role) == (a, b, "evaluate"):
            start, end = fields["span"]
            lesson.transfers[cid] = dict(
                value=f"Q{q}, E{e} → {fields['answer']}",
                adapter=f"Read the {_ordinal(fields['index'])} name from [{start}, {end}).\n"
                + dict(details)["Names in text order"]
                + ("\nRechecked event → " + dict(details).get("Learned equivalent event", "")
                   if fields.get("isolated_review") else ""),
            )
