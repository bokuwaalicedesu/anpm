"""Attach measured unit abbreviations or elisions to an existing signed graph."""

import hashlib
import re
from moc_count_lesson import unit_forms
from moc_three_port_calculus import (
    ALPHABET,
    FRAME,
    VERSION,
    graph,
    programs,
    evaluate,
    parse,
)
from moc_three_port_induction import labels_ok, foreground, WITNESSES
from moc_context_links import contract_id, remember

SCHEMA = "common-rate-alias.v1"
EXPR = re.compile(r"\b([1-9][0-9]{0,5}) +([a-z]{1,20}(?:(?: +per +|/)[a-z]{1,20})?)\b")


def shape(prompt):
    if (
        not isinstance(prompt, str)
        or not prompt.rstrip().endswith("?")
        or prompt.count("?") != 1
        or not ALPHABET.fullmatch(prompt)
        or len(re.findall("[0-9]+", prompt)) != 3
        or parse(prompt)
    ):
        return None
    tokens = list(EXPR.finditer(prompt))
    if len(tokens) != 3 or any(
        prompt[: m.start()].rstrip().endswith(("-", "/", "+", ".")) for m in tokens
    ):
        return None
    ports = []
    for i, m in enumerate(tokens):
        inherited = i < 2 and prompt[m.end(1) : tokens[i + 1].start()].strip() == "and"
        unit = tokens[i + 1][2] if inherited else m[2]
        ports.append(
            dict(
                start=m.start(1),
                end=m.end(1),
                value=int(m[1]),
                unit=unit,
                literal=m[2],
                unit_start=m.start(2),
                unit_end=m.end(2),
                inherited=inherited,
            )
        )
    words = [x["unit"] for x in ports]
    if len(set(words)) != 2:
        return None
    scalar = next(i for i, w in enumerate(words) if words.count(w) == 1)
    rates = [i for i in range(3) if i != scalar]
    coeff = words[rates[0]]
    if len(coeff) > 5 and "/" not in coeff and " per " not in coeff:
        return None
    t = words[scalar]
    if not t.isalpha() or len(t) < 2:
        return None
    base = unit_forms(t)[0]
    order = tuple(rates + [scalar])
    layout = prompt
    for i in reversed(range(3)):
        col = ports[i]
        extent = col["end"]
        replacement = "#"
        if i == scalar:
            extent = col["unit_end"]
            replacement += " " + base
        layout = layout[: col["start"]] + replacement + layout[extent:]
    form = hashlib.sha256(" ".join(layout.split()).encode()).hexdigest()
    return dict(FRAME, scope=SCHEMA, form=form), ports, order, base


def change(text, vector):
    key, ports, order, base = shape(text)
    for idx in reversed(range(3)):
        col = ports[idx]
        v = vector[order.index(idx)]
        num = str(v)
        end = col["end"]
        if idx == order[-1]:
            num += " " + unit_forms(base)[int(v != 1)]
            end = col["unit_end"]
        text = text[: col["start"]] + num + text[end:]
    if shape(text)[0] != key:
        raise ValueError("Input mutation left the original context.")
    return text


def dimensions(folder, text):
    from moc_three_port_teacher import call, obj, STRING

    return call(
        folder,
        "dimensions",
        "Review the complete question independently. Is this a single scalar result from "
        "two quantities with equally dimensioned rates applied over exactly the same "
        "complete interval? Reject if a start offset, missing condition, exceptional "
        "value, further conversion, explanation request, or unknown initial state matters. "
        "Give the full unabridged unit shared by both numerators, its common abbreviation, "
        "and the full shared denominator unit. Give the decisive words from the source.",
        text,
        obj(
            dict(
                result=dict(type="string", enum=["yes", "no"]),
                numerator=STRING,
                abbreviation=STRING,
                denominator=STRING,
                decisive=STRING,
            )
        ),
    )


def checked(folder, tag, q):
    from moc_three_port_teacher import call, obj, STRING

    return call(
        folder,
        tag,
        "Answer using the supplied facts alone. If there is a unique "
        "numeric answer, give its exact integer and physical unit. If not, put unknown "
        "for both fields.",
        q,
        obj(dict(value=STRING, unit=STRING)),
    )


def boundary(q):
    return (
        "Correction to the story below. It is unknown whether both rates applied throughout the whole interval.\n"
        + q
    )


def units(folder, rate):
    from moc_three_port_teacher import call, obj, STRING

    return call(
        folder,
        "unit-expansion",
        "Write out the units of this rate in full (DO NOT convert anything). "
        "Which full unit comes BEFORE 'per'? Which full unit comes AFTER 'per'? "
        "What is the one-word abbreviation of just the unit BEFORE 'per'?",
        rate,
        obj(dict(before=STRING, after=STRING, symbol=STRING)),
    )


def explicit_question(text, ports, order, numerator, denominator):
    for i in reversed(order[:2]):
        port = ports[i]
        literal = unit_forms(numerator)[int(port["value"] != 1)] + " per " + denominator
        if port["inherited"]:
            text = text[: port["end"]] + " " + literal + text[port["end"] :]
        else:
            text = text[: port["unit_start"]] + literal + text[port["unit_end"] :]
    return text


def handle(prompt, store, run, stage, admission):
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_rate_alias_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 0:
            return False
        if rc == 1:
            apply_serve(take_json(out), run, stage, admission)
            return True
    parsed = shape(prompt)
    if not parsed:
        return False
    key, ports, order, base = parsed
    language = (store.lookup_execution(key) or {}).get("program") or []
    if (
        len(language) != 6
        or language[0] != VERSION
        or not labels_ok(language[3:])
        or not re.fullmatch("[a-z]{2,20}", language[2])
        or language[2] == base
    ):
        return False
    try:
        code = bytes.fromhex(language[1])
        if code not in programs(order):
            return False
        target = graph(code)
        procedure = (store.lookup_execution(target) or {}).get("program")
        if not procedure or list(procedure) != [VERSION, code.hex()]:
            return False
        y = evaluate(code, ports)
    except (ValueError, TypeError):
        return False
    roles = {
        name: dict(label=label, **port)
        for name, label, port in zip("abc", language[3:], ports)
    }
    answer_unit = unit_forms(language[2])[int(abs(y) != 1)]
    admission(
        "hit",
        "Verified quantity roles and rate units",
        "ok",
        contract=key,
        receipt_contract_id=contract_id(key),
    )
    stage(
        "three_port_expression",
        "Apply an existing graph through newly taught unit notation",
        "ok",
        dict(
            roles=roles,
            output=y,
            unit=answer_unit,
            postfix=code.hex(),
            graph_contract_id=contract_id(target),
        ),
    )
    run.update(
        route="moc",
        accepted=True,
        variant="three_port_expression",
        answer=f"{y} {answer_unit}",
        prompt_rows=0,
        decode_rows=0,
        program=procedure,
        bindings=roles,
        contract_id=contract_id(key),
    )
    return True


def prove(store, item, folder, parsed):
    from moc_three_port_teacher import annotate

    q = item["prompt"]
    key, ports, order, base = parsed
    expression = ports[order[1]]["unit"]
    votes = {}
    votes["annotation"], a = annotate(folder, q)
    votes["context"], scope = dimensions(folder, q)
    if (
        scope["result"] != "yes"
        or a["judgment"] != "clear"
        or not scope["decisive"]
        or q.count(scope["decisive"]) != 1
    ):
        raise ValueError("Missing or incomplete relationship.")
    votes["unit"], expanded = units(folder, expression)
    if any(not re.fullmatch("[a-z]{2,20}", expanded[k]) for k in ("before", "after")):
        raise ValueError("Unresolved physical unit.")
    names = unit_forms(expanded["before"])
    if names[0] == base or unit_forms(expanded["after"])[0] != base:
        raise ValueError("Incompatible denominator.")
    labels = [a[k] for k in ("first", "second", "third")]
    if labels[order[0]] == labels[order[1]]:
        for i in order[:2]:
            labels[i] += " " + "ABC"[i]
    if not labels_ok(labels):
        raise ValueError("Unusable role names.")
    aliases = set(names)
    if "/" in expression:
        aliases.add(expression.split("/")[0])
    if a["unit"] not in aliases:
        raise ValueError("Output and numerator units disagree.")
    expanded_q = explicit_question(q, ports, order, names[0], base)
    ready = parse(expanded_q)
    if not ready or ready[2] != order or ready[3] != names:
        raise ValueError("Explicit units do not pass dimensional analysis.")

    def result(name, text):
        votes[name], answer = checked(folder, name, text)
        if (
            not re.fullmatch("-?[0-9]{1,13}", answer["value"])
            or answer["unit"] not in aliases
        ):
            raise ValueError("Output or unit disagreed in " + name)
        return int(answer["value"])

    y = result("amount", q)
    if not foreground(y, aliases, item["teacher_answer"]):
        raise ValueError("No agreement with the actual visible answer.")
    if result("expanded", expanded_q) != y:
        raise ValueError("Expanding abbreviated or inherited units changed the result.")
    votes["partial"], unresolved = checked(folder, "partial", boundary(q))
    if unresolved != {"value": "unknown", "unit": "unknown"}:
        raise ValueError("A missing exposure condition was ignored.")
    candidates = [code for code in programs(order) if evaluate(code, ports) == y]
    for i, vector in enumerate(WITNESSES):
        text = change(q, vector)
        alt = result("contrast" + str(i), text)
        if i == len(WITNESSES) - 1 and len(candidates) != 1:
            raise ValueError("Ambiguous program before final trial.")
        candidates = [
            code for code in candidates if evaluate(code, shape(text)[1]) == alt
        ]
        if not candidates:
            raise ValueError("Contradictory worked examples.")
    (code,) = candidates
    target = graph(code)
    saved = store.lookup_execution(target)
    if not saved or list(saved["program"]) != [VERSION, code.hex()]:
        raise ValueError("No corresponding signed numerical graph.")
    return (key, [VERSION, code.hex(), names[0], *labels], target, votes)


def qualify(item, store, guess):
    q = item.get("prompt")
    parsed = shape(q)
    if (
        not parsed
        or item.get("image_present")
        or not item.get("teacher_id")
        or item.get("teacher_finish") not in ("eos", "stop")
        or store.lookup_execution(parsed[0])
        or not any(store.lookup_execution(graph(code)) for code in programs(parsed[2]))
    ):
        return None
    from moc_connected_teacher import teacher_configuration
    from moc_router_cycle import _lock, _save
    from moc_three_port_teacher import directory

    config = teacher_configuration()
    if (
        item.get("teacher_adapter", config["adapter"]) != config["adapter"]
        or item.get("teacher_identity", config) != config
    ):
        return None
    folder = directory(store, q)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder.parent / "acquisition.lock", blocking=True):
        try:
            context, statement, target, votes = prove(store, item, folder, parsed)
        except (ValueError, KeyError, TypeError) as error:
            return dict(
                decision="withheld", proposed_domain=guess, rules=[], reason=str(error)
            )
        evidence = dict(
            teacher_request_id=item["teacher_id"],
            evidence=folder.name,
            validation="verified unit expansion, rate sensitivity, tie, reversal and unknown applicability",
        )
        _save(
            folder / "alias-proof.json",
            dict(
                teacher=config,
                receipt=evidence,
                contract=context,
                graph=contract_id(target),
                program=statement,
                votes=votes,
            ),
        )
        remember(store.path, context, "evaluate", target, "a,b,c", "quantity")
        store.admit(context, statement, evidence)
        return dict(
            decision="admitted",
            proposed_domain=guess,
            rules=[],
            frames=1,
            component=contract_id(target),
            contract_id=contract_id(context),
            reason="Linked the new quantity wording to an existing three-input procedure.",
        )
