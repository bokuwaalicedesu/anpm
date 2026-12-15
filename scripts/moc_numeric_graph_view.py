"""Read-only graph projection of ordered integer programs and duration bindings."""

import re
import zlib

from moc_goods_graph_view import _Projection


INPUT = {
    "a": ("Input A", "Numerical value assigned to input A by the calling reader."),
    "b": ("Input B", "Numerical value assigned to input B by the calling reader."),
    "c": ("Input C", "Numerical value assigned to input C by the calling reader."),
    "divisor": ("Divisor", "The required multiple must be divisible by this input."),
    "exclusive_limit": ("Upper limit", "This integer is strictly excluded."),
    "base": ("Base", "The number raised to the power."),
    "exponent": ("Exponent", "The power applied to the base."),
    "known_price": ("First price", "Cost of the first item in dollars."),
    "multiplier": ("Multiplier", "How many times as expensive the second item is."),
    "whole": ("Total time", "Duration of the full event."),
    "used_a": ("First period", "Duration of one period within the event."),
    "used_b": ("Second period", "Duration of the other disjoint period."),
}
DURATIONS = ("whole", "used_a", "used_b")
OP = {
    "subtract": ("Subtract", "Subtract the right operand from the left operand."),
    "add": ("Add", "Add the two operands."),
    "absdiff": ("Absolute gap", "Take the absolute value of the difference between the two operands."),
    "floor_divide": ("Round down", "Divide the left operand by the right and round down."),
    "multiply": ("Multiply", "Multiply the two operands."),
    "modular_power": ("Power mod 10", "Compute the power modulo 10 to obtain its last digit."),
}


def _project(code, names, opcodes, title, output, summary):
    view = _Projection()
    stack = []
    for i, byte in enumerate(code):
        op = opcodes[byte]
        if op in names:
            label, description = INPUT[op]
            address = view.node("input", "input", label, description, port=op, offset=i)
        elif isinstance(op, int):
            address = view.node(
                "constant", "literal", f"Constant {op}",
                f"Integer literal {op} in the stored calculation.", value=op, offset=i
            )
        else:
            label, description = OP[op]
            address = view.node("operation", op, label, description, offset=i)
            ports = ("base", "exponent", "modulus") if op == "modular_power" else ("left", "right")
            operands = stack[-len(ports):]
            del stack[-len(ports):]
            for slot, source in zip(ports, operands, strict=True):
                view.edge(source, address, "operand", slot.capitalize() + " operand", operand_side=slot)
        stack.append(address)
    terminal = view.node("output", "output", output, "The result returned by the last instruction.")
    view.edge(stack.pop(), terminal, "result", "Produces the answer")
    return dict(title=title, nodes=view.nodes, edges=view.edges, code_bytes=len(code),
                summary=summary + " Each instruction has a byte offset. The final result label is for display.")


def _integer(contract, program):
    from moc_discrete_relation import PROGRAMS, PORTS, key, unpack

    name = contract.get("operation")
    if not isinstance(name, str) or name not in PROGRAMS or contract != key(name):
        raise ValueError("Unrecognized integer contract.")
    try:
        terms = unpack(name, program)
    except (zlib.error, RecursionError) as exc:
        raise ValueError("Cannot decode the stored integer language rules.") from exc
    title, result, summary = (
        ("Largest multiple below a limit", "Largest multiple",
         "Exclude the upper limit, divide by the divisor, round down and multiply back. "
         "Both reads of the divisor refer to the same input.")
        if name == "multiple" else
        ("Last digit of an integer power", "Last digit",
         "Read the base and exponent. Reduce the power modulo ten.")
    )
    codes = (*PORTS[name], 1, 10, "subtract", "floor_divide", "multiply", "modular_power")
    summary += f" The separate language field has {sum(map(len, terms.values()))} entries."
    return _project(bytes.fromhex(program[1]), PORTS[name], codes, title, result, summary)


def _duration(contract, program):
    from moc_interval_induction import GRAPH, FRAME, VERSION, supported_code

    if len(program) != 2 or program[0] != VERSION or not re.fullmatch("[0-9a-fA-F]{6,10}", program[1]):
        raise ValueError("Invalid duration record.")
    code = bytes.fromhex(program[1])
    if contract == GRAPH:
        if not supported_code(code):
            raise ValueError("Invalid duration arithmetic.")
        return _project(
            code, DURATIONS, {**dict(enumerate(DURATIONS)), 32: "add", 33: "subtract"},
            "Time outside two periods", "Remaining time",
            "Subtract two disjoint periods from the whole in the stored operation order."
        )
    if (contract.get("operation") != FRAME["operation"]
            or contract.get("domain") != FRAME["domain"]
            or not re.fullmatch("[a-f0-9]{64}", str(contract.get("form")))
            or not re.fullmatch("[a-z]{1,24}", str(contract.get("unit")))
            or sorted(code[:3]) != [0, 1, 2] or code[3:] not in (b"", b"\x01")):
        raise ValueError("Invalid duration role mapping.")
    view = _Projection()
    for i, name in enumerate(DURATIONS):
        label, description = INPUT[name]
        mention = code[i] + 1
        view.node("input", "bind", f"{label} · #{mention}", description +
                  f" Read duration {mention} in text order.", port=name, offset=i)
    return dict(
        title=f"Time roles · {contract['unit']} · {contract['form'][:4]}",
        summary="This wording maps three durations to the shared calculation. "
                "The numbers on the displayed nodes identify the order of mentions in the prompt."
                + (" Zero time remaining is excluded." if code[3:] else ""),
        nodes=view.nodes, edges=view.edges, code_bytes=len(code)
    )


def _pair(contract, program):
    from moc_two_port_frames import VERSION, FAMILIES, PORTS, graphkey

    shape = contract.get("shape")
    if (len(program) != 2 or program[0] != VERSION
            or not re.fullmatch("0[0-5]", program[1])
            or not isinstance(shape, str) or not re.fullmatch("[a-f0-9]{64}", shape)
            or contract.get("operation") != "bind_pair"):
        raise ValueError("Invalid ordered input binding.")
    code = int(program[1], 16)
    family = FAMILIES[code // 2]
    if contract.get("domain") != graphkey(family)["domain"]:
        raise ValueError("The two inputs belong to another domain.")
    names = PORTS[family] if family != "BOTH" else ("known_price", "multiplier")
    title = {"multiple":"Multiple", "power_digit":"Power", "BOTH":"Price"}[family]
    view = _Projection()
    for i, name in enumerate(names):
        label, description = INPUT[name]
        mention = 2-i if code % 2 else i+1
        view.node("input", "bind", f"{label} · #{mention}",
                  f"{description} Read number {mention} in text order.", port=name, offset=0)
    return dict(title=f"{title} input order · {shape[:4]}",
                summary="One byte selects a numerical procedure and its two inputs. "
                        "The two markers show their order of appearance in a matching question.",
                nodes=view.nodes, edges=view.edges, code_bytes=1)


def _fixed_factor(contract, program):
    from moc_fixed_price import VERSION

    shape = contract.get("shape")
    if (len(program) != 2 or program[0] != VERSION
            or not re.fullmatch("[0-9a-fA-F]{4}", program[1])
            or not isinstance(shape, str) or not re.fullmatch("[a-f0-9]{64}", shape)
            or contract.get("operation") != "bind_fixed_factor"
            or contract.get("domain") != "basic_economics"):
        raise ValueError("Invalid price and multiplier record.")
    word, factor = bytes.fromhex(program[1])
    if not 1 < factor < 100:
        raise ValueError("Invalid written multiplier.")
    view = _Projection()
    view.node("input", "bind", "First price",
              "Read the dollar amount from the current question.", port="known_price")
    view.node("input", "bind", f"Factor ×{factor}",
              f"Word {word + 1} in this wording expresses a multiplier of {factor}. "
              "Byte 0 holds the word position and byte 1 holds the multiplier.",
              port="multiplier", offset=1)
    return dict(title=f"Price factor ×{factor} · {shape[:4]}",
                summary="For this wording, the first price varies. The multiplier is fixed by a verified word.",
                nodes=view.nodes, edges=view.edges, code_bytes=2)


def _three_formula(code, names):
    from moc_three_port_calculus import supported_code

    if not supported_code(code):
        raise ValueError("Invalid three-input operation order.")
    left, right, scale = (names[code[i]] for i in (0, 1, 3))
    symbol = "+" if code[2] == 32 else "−"
    subtotal = f"{left} {symbol} {right}"
    grouped = f"|{subtotal}|" if code[2] == 36 else f"({subtotal})"
    return f"{grouped} × {scale}"


def three_port_fields(details):
    """Interpret source locations and ordered operations recorded during execution."""
    try:
        code = bytes.fromhex(details["postfix"])
        ports = [details["roles"][k] for k in "abc"]
        sections = [
            (f"{k} · {port['label']}",
             f"{port['value']} {port['unit']}    ·    [{port['start']}, {port['end']})"
             + ("    ·    shared unit" if port.get("inherited") else ""))
            for k, port in zip("ABC", ports, strict=True)
        ]
        formula = _three_formula(code, [p["value"] for p in ports])
        sections.append(("Entered quantities", "Positions count characters from zero to just beyond the quantity."))
        sections.insert(0, ("Calculation", f"{formula} = {details['output']} {details['unit']}"))
        return sections
    except (TypeError, KeyError, ValueError):
        return []


def _three_port(contract, program):
    if (len(program) not in (2, 6) or program[0] != "three-port-expression.v1"
            or not re.fullmatch("[a-f0-9]{10}", program[1])):
        raise ValueError("Malformed three-input program.")
    code = bytes.fromhex(program[1])
    ports = ("a", "b", "c")
    ops = {0:"a", 1:"b", 2:"c", 32:"add", 33:"subtract", 34:"multiply", 36:"absdiff"}
    from moc_three_port_calculus import graph

    formula = _three_formula(code, ("A", "B", "C"))
    if contract == graph(code) and len(program) == 2:
        return _project(code, ports, ops, formula, "Result",
                        "The calling reader supplies three quantities. The stored formula is " + formula + ".")
    if contract.get("operation") != "three_port_binding" or len(program) != 6:
        raise ValueError("Invalid three-input roles.")
    view = _Projection()
    for name, label in zip(ports, program[3:], strict=True):
        brief = label.replace("_"," ")
        view.node("input","bind", f"{name.upper()} · {brief[:17]}",
                  f"In this wording, {name.upper()} represents {brief}.", port=name)
    return dict(title=f"Three inputs · {program[2]}",
                summary=f"This wording uses {formula} and returns a quantity in {program[2]}.",
                nodes=view.nodes, edges=view.edges)


def _show_claim(text):
    for i, label in enumerate(("A", "B", "C")):
        text = text.replace("{"+str(i)+"}", "["+label+"]")
    return text


def _rate_group(contract, program):
    from moc_rate_composition import decode
    if len(program)!=2 or program[0]!=contract["policy"] or contract.get("operation")!="compose_rate_claims":
        raise ValueError("Invalid combined rate reader.")
    rows = {r["source"]: r for group in decode(program[1]) for r in group}
    view = _Projection()
    for key, label in (("claim","Statement"),("goal","Question"),("basis","Rate unit")):
        items = sorted({_show_claim(r[key]) for r in rows.values()})
        detail = "\n".join(items[:8])
        if len(items)>8:
            detail += f"\n… plus {len(items)-8} more"
        view.node("input","bind",label,detail)
    target = view.node("operation","choose","Bind quantities",
                       "Compare all three with the same group of lessons. Match the entire description and question.")
    for i, label in enumerate(("Statement","Question","Units")):
        view.edge(i, target, "operand", label)
    return dict(kind="rate_reader", title="Combine rate clauses", rows=rows,
                summary=f"{len(rows)} verified examples. The language rules can draw the description, "
                        "question and units from different examples in a compatible group.",
                nodes=view.nodes, edges=view.edges)


def decode_component(contract, program):
    if contract["policy"] == "typed-rate-clause-set.v1":
        return _rate_group(contract,program)
    if contract["policy"] == "three-port-expression.v1":
        return _three_port(contract, program)
    if contract["policy"] == "fixed-factor.v1":
        return _fixed_factor(contract, program)
    if contract["policy"] == "typed-two-port.v1":
        return _pair(contract, program)
    if contract["policy"] == "discrete-integer-language.v1":
        return _integer(contract, program)
    if contract["policy"] == "duration-remainder.v1":
        return _duration(contract, program)
    return None


def mark_execution(lesson, run):
    """Light a matching straight-line program without inventing intermediate values."""
    projection = lesson.view.full_projection
    for entry in run.get("stages", ()):
        kind = entry.get("name")
        if (entry.get("status") != "ok"
                or kind not in ("discrete_equation", "duration_equation", "relative_price", "three_port_expression")):
            continue
        fields = entry.get("details", {})
        graph = projection.nodes.get(fields.get("graph_contract_id"))
        if not graph or not graph.record:
            continue
        record = graph.record
        if kind == "relative_price":
            from moc_two_port_frames import BOTH, MONEY_GRAPH
            if record.contract != BOTH or record.graph != MONEY_GRAPH:
                continue
        elif (not record.decoded or record.decoded.get("error")
                or record.program[1:2] != [fields.get("postfix")]):
            continue
        lesson.lit.add(graph.key)
        lesson.lit.update(f"{graph.key}/{i}" for i in range(record.step_count))
        reader_id = fields.get("reader_contract_id", run.get("contract_id"))
        if not reader_id or reader_id == graph.key:
            continue
        for link_key, dendrite in projection.dendrites.items():
            if (dendrite.sender, dendrite.receiver, dendrite.link.role) != (reader_id, graph.key, "evaluate"):
                continue
            frame = projection.nodes[dendrite.sender].record
            if not frame.decoded or frame.decoded.get("error"):
                continue
            ports = tuple(node.get("port") for node in frame.decoded["nodes"])
            bindings = fields.get("roles", {})
            evidence = {}
            if kind=="three_port_expression" and frame.decoded.get("kind")=="rate_reader":
                ids = fields.get("grounds", {})
                available = frame.decoded["rows"]
                if (set(ids) != {"claim","goal","rate_units"}
                        or not all(i in available and i in projection.nodes for i in ids.values())
                        or available[ids["claim"]]["code"] != fields["postfix"]):
                    continue
                evidence = {label:available[key] for label,key in ids.items()}
                ports = ("a","b","c")
            if not ports or set(bindings) != set(ports) or not set(ports).issubset(INPUT):
                continue
            values = [bindings[k].get("value") if isinstance(bindings[k], dict) else bindings[k] for k in ports]
            if any(x is None for x in values):
                continue
            value = " · ".join(f"{INPUT[k][0]} {x}" for k, x in zip(ports, values))
            lesson.lit.add(frame.key)
            lesson.lit.update(f"{frame.key}/{i}" for i in range(frame.step_count))
            explanation = "Bound numerical inputs."
            if kind == "relative_price" and "second_price" in fields and "output" in fields:
                value = f"First price ${values[0]:,} · ×{values[1]}"
                explanation = f"Second item ${fields['second_price']:,}. Both items ${fields['output']:,}."
            elif kind == "three_port_expression":
                value = " · ".join(f"{k.upper()} = {x}" for k,x in zip(ports, values))
                explanation = f"{record.title} returned {fields['output']} {fields['unit']}."
                if evidence:
                    explanation += ("\n\nStatement    " + _show_claim(evidence["claim"]["claim"])
                                    + "\nQuestion    " + _show_claim(evidence["goal"]["goal"])
                                    + "\nRate unit    " + evidence["rate_units"]["basis"])
            elif "output" in fields:
                explanation += f" The graph returned {fields['output']} {fields.get('unit', '')}".rstrip() + "."
            lesson.transfers[link_key] = dict(value=value, adapter=explanation)
