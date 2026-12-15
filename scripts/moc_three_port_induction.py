"""Learn two meanings for one three-input relationship from a verified minimal pair."""

import re

from moc_context_links import contract_id, remember
from moc_three_port_calculus import (
    VERSION,
    LABEL,
    evaluate,
    graph,
    infer,
    parse,
    programs,
    substitute,
)

# Three one-factor changes, a tie, and an independent reversal challenge.
WITNESSES = ((8, 3, 2), (2, 3, 2), (8, 6, 2), (8, 3, 5), (7, 7, 3), (1, 9, 4))
LETTERS = "abc"


def labels_ok(words):
    return (
        len(words) == 3
        and all(isinstance(word, str) and LABEL.fullmatch(word) for word in words)
        and len({word.casefold() for word in words}) == 3
    )


def handle(prompt, store, run, stage, admission):
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_three_port_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 0:
            return False
        if rc == 1:
            apply_serve(take_json(out), run, stage, admission)
            return True
    candidate = parse(prompt)
    if candidate is None:
        return False
    key, slots, order, forms = candidate
    language = (store.lookup_execution(key) or {}).get("program") or []
    if (
        len(language) != 6
        or language[0] != VERSION
        or language[2] != forms[0]
        or not labels_ok(language[3:])
    ):
        return False
    try:
        code = bytes.fromhex(language[1])
        if code not in programs(order):
            return False
        destination = graph(code)
        procedure = (store.lookup_execution(destination) or {}).get("program")
        if not procedure or list(procedure) != [VERSION, code.hex()]:
            return False
        output = evaluate(code, slots)
    except (ValueError, TypeError):
        return False
    roles = {}
    for key_name, port, label in zip(LETTERS, slots, language[3:]):
        roles[key_name] = dict(
            label=label,
            start=port["start"],
            end=port["end"],
            value=port["value"],
            unit=port["unit"],
        )
    unit = forms[int(abs(output) != 1)]
    admission(
        "hit",
        "Three inputs match an independently checked reading",
        "ok",
        contract=key,
        receipt_contract_id=contract_id(key),
    )
    stage(
        "three_port_expression",
        "Read three quantities and evaluate the learned equation",
        "ok",
        dict(
            roles=roles,
            output=output,
            unit=unit,
            postfix=code.hex(),
            graph_contract_id=contract_id(destination),
        ),
    )
    run.update(
        route="moc",
        accepted=True,
        variant="three_port_expression",
        answer=f"{output} {unit}",
        prompt_rows=0,
        decode_rows=0,
        program=procedure,
        bindings=roles,
        contract_id=contract_id(key),
    )
    return True


def verify_frame(store, question, *, change_goal=False):
    from moc_three_port_teacher import annotate, directory, solve, polarity

    key, slots, order, forms = parse(question)
    folder = directory(store, question)
    folder.mkdir(exist_ok=True, parents=True)
    uid, a = annotate(folder, question)
    labels = [a[name] for name in ("first", "second", "third")]
    if a["judgment"] != "clear" or not labels_ok(labels) or a["unit"] not in forms:
        raise ValueError("No distinct, ordered roles and unit.")
    goal_id = None
    if change_goal:
        from moc_three_port_teacher import goal_pair

        goal_id, (condition, opposite) = goal_pair(folder, question)
    else:
        condition, opposite = polarity(question, a)
    exercises = [("independent", question)]
    exercises.extend(
        ("probe" + str(i), substitute(question, values))
        for i, values in enumerate(WITNESSES)
    )
    tests = []
    for tag, text in exercises:
        answer = solve(folder, tag, text)
        if parse(text)[0] != key or answer["unit"] not in forms:
            raise ValueError("Unit or context mismatch in " + tag)
        tests.append(answer)
    candidates = infer(order, tests[:-1])
    if len(candidates) != 1:
        raise ValueError("The independent observations do not identify one procedure.")
    (code,) = candidates
    if evaluate(code, parse(tests[-1]["prompt"])[1]) != tests[-1]["value"]:
        raise ValueError("The unused numerical challenge disagrees.")
    return dict(
        prompt=question,
        annotation=uid,
        condition=condition,
        opposite=opposite,
        goal_id=goal_id,
        contract=key,
        unit=forms[0],
        labels=labels,
        code=code.hex(),
        tests=tests,
    )


def same_labels(first, second, parsed):
    _, slots, order, _ = parsed
    for index, (left, right) in enumerate(zip(first["labels"], second["labels"])):
        if left == right:
            continue
        # The scalar is dimensionally fixed. "weeks" and "number of weeks"
        # can name it in two different ways. Do not generalize the rate labels.
        literal = slots[index]["unit"]
        if (
            index != order[-1]
            or literal not in left.split()
            or literal not in right.split()
        ):
            return False
    return True


def foreground(value, unit_forms, answer):
    if not isinstance(answer, str):
        return False
    written = answer.replace("**", "").replace("−", "-")
    results = re.findall(
        r"(?<![\d.])(-?[0-9]{1,13})\s+("
        + "|".join(map(re.escape, unit_forms))
        + r")\b",
        written,
    )
    return bool(results and int(results[-1][0]) == value)


def qualify(item, store, guess):
    source = item.get("prompt")
    parsed = parse(source)
    if not parsed or item.get("image_present") or not item.get("teacher_id"):
        return None
    if item.get("teacher_finish") not in ("eos", "stop") or store.lookup_execution(
        parsed[0]
    ):
        return None
    from moc_connected_teacher import teacher_configuration
    from moc_router_cycle import _lock, _save
    from moc_three_port_teacher import annotate, directory, polarity, contrast

    config = teacher_configuration()
    if item.get("teacher_adapter", config["adapter"]) != config["adapter"]:
        return None
    if item.get("teacher_identity") and item["teacher_identity"] != config:
        return None
    folder = directory(store, source)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder.parent / "acquisition.lock", blocking=True):
        try:
            _, proposal = annotate(folder, source)
            change_goal = False
            try:
                yes, no = polarity(source, proposal)
            except ValueError:
                from moc_three_port_teacher import goal_pair

                _, (yes, no) = goal_pair(folder, source)
                change_goal = True
            other = source.replace(yes, no)
            reverse_parse = parse(other)
            if (
                not reverse_parse
                or parsed[0] == reverse_parse[0]
                or parsed[2:] != reverse_parse[2:]
            ):
                raise ValueError(
                    "The counterfactual changed the inputs instead of the condition."
                )
            first = verify_frame(store, source, change_goal=change_goal)
            y = first["tests"][0]["value"]
            if not foreground(y, parsed[3], item.get("teacher_answer")):
                raise ValueError(
                    "The displayed answer did not confirm the independent result."
                )
            second = verify_frame(store, other, change_goal=change_goal)
            if first["code"] == second["code"] or not same_labels(
                first, second, parsed
            ):
                raise ValueError("The changed premise did not isolate one alternative.")
            if second["condition"] != no or second["opposite"] != yes:
                raise ValueError(
                    "The teacher did not independently confirm the inverse premise."
                )
            z = second["tests"][0]["value"]
            if y == z:
                raise ValueError(
                    "The original quantities do not separate the conditions."
                )
            unclear = contrast(folder, source, yes, no)
            if unclear["value"] is not None:
                raise ValueError("A missing condition produced a definite answer.")
            options = unclear.get("alternatives")
            if options and (
                {v for v, _ in options} != {y, z}
                or not all(unit in parsed[3] for _, unit in options)
            ):
                raise ValueError("The alternatives do not agree with the two readings.")
            frames = [first, second]
            plans = []
            for frame in frames:
                code = bytes.fromhex(frame["code"])
                destination = graph(code)
                language = [VERSION, code.hex(), frame["unit"], *frame["labels"]]
                numeric = [VERSION, code.hex()]
                plans.append((destination, numeric, frame["contract"], language))
                for key, expected in (
                    (destination, numeric),
                    (frame["contract"], language),
                ):
                    current = store.lookup_execution(key)
                    if current and list(current["program"]) != expected:
                        raise ValueError("A lesson conflicts with an earlier record.")
        except (ValueError, KeyError, TypeError) as error:
            return dict(
                decision="withheld", proposed_domain=guess, rules=[], reason=str(error)
            )
        evidence = dict(
            teacher_request_id=item["teacher_id"],
            evidence=folder.name,
            validation="dimensional compatibility, swapped premise, independent input changes and ambiguity",
        )
        _save(
            folder / "lesson.json",
            dict(
                origin=evidence,
                teacher=config,
                frames=frames,
                ambiguous=unclear,
                original_visible_answer=item["teacher_answer"],
            ),
        )
        # Publish original last for interruptibility and checkpoint-backed replay.
        for destination, numeric, key, language in reversed(plans):
            if not store.lookup_execution(destination):
                store.admit(destination, numeric, evidence)
            remember(store.path, key, "evaluate", destination, "a,b,c", "quantity")
            if not store.lookup_execution(key):
                store.admit(key, language, evidence)
        return dict(
            decision="admitted",
            proposed_domain=guess,
            rules=[],
            frames=len(frames),
            contract_id=contract_id(plans[0][2]),
            component=contract_id(plans[0][0]),
            reason="Learned two distinct three-input relations and checked the ambiguous reading.",
        )
