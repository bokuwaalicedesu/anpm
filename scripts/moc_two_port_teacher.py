"""Ask the teacher to qualify an uncovered two-input surface form for a typed graph."""

from hashlib import sha256
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id, remember
from moc_count_guard_language import STRING, call, obj
from moc_discrete_teacher import identify, outcomes
from moc_router_cycle import _save, _lock

VERSION = "typed-two-port.v1"


def propose(folder, q, money):
    if not money:
        return identify(folder, q)
    return call(
        folder,
        "identify",
        "Identify the problem. BOTH means there are just two distinct objects. One exact price is given. "
        "The other costs exactly a given multiplier times that price. The question asks "
        "for the sum for one of each. Quantity of identical copies, a comparison asking for the difference, "
        "additional conditions or any uncertainty require OTHER. Give the exact known price in dollars then the "
        "multiplier as bare numerical strings.",
        q,
        obj(
            {
                "task": {"type": "string", "enum": ["BOTH", "OTHER"]},
                "first": STRING,
                "second": STRING,
            }
        ),
    )


def directory(store, q):
    return (
        store.path
        / VERSION
        / contract_id(teacher_configuration())
        / sha256(q.encode()).hexdigest()
    )


def contrast(family):
    # Include a semantic near miss so a constant 'compatible' classifier cannot pass.
    return {
        "multiple": "Give the largest multiple of 8 less than or equal to 32.",
        "power_digit": "Which digit occupies the tens column of 8 raised to 5?",
        "BOTH": "One item costs $11. A second costs 5 times as much. How much will the second alone cost?",
    }[family]


def worked(folder, name, q):
    from moc_connected_teacher import request_teacher, valid_meter
    from moc_ram_guard import require_headroom
    import json

    instruction = (
        "Solve the following question carefully. Explain your reasoning briefly. "
        "If any detail is unclear, give no answer. If there is one definite answer, "
        "on a separate final line write 'RESULT = n' with a single integer in place of n."
    )
    path = folder / (name + ".json")
    if path.is_file():
        receipt = json.loads(path.read_bytes())
        if receipt["prompt"] != q or receipt["instruction"] != instruction:
            raise ValueError("Changed exercise.")
        n = receipt["native"]
    else:
        require_headroom()
        n = request_teacher(
            [dict(role="system", content=instruction), dict(role="user", content=q)],
            max_tokens=1400,
        )
        _save(path, dict(prompt=q, instruction=instruction, native=n))
    if (
        n.get("teacher_identity") != teacher_configuration()
        or n.get("finish_reason") != "eos"
        or not valid_meter(n)
    ):
        raise ValueError("No complete, metered worked exercise.")
    text = n["answer"].replace("**", "").strip()
    matches = re.findall(r"(?im)^\s*RESULT\s*=\s*([0-9]{1,9})\.?\s*$", text)
    terminal = re.fullmatch(
        r"RESULT\s*=\s*[0-9]{1,9}\.?", text.splitlines()[-1].strip(), re.I
    )
    if not matches or (not terminal and len(set(matches)) > 1):
        raise ValueError("Teacher did not state a unique final integer.")
    if len(set(matches)) > 1 or not terminal:
        # Do not choose a convenient result line. Ask an independent
        # question, without disclosing either number or the oracle.
        uid, check = call(
            folder,
            name + "-resolve",
            "Work out the calculation before giving a single integer. "
            "Take special care with exact equality, decimal positions and the requested quantity.",
            q,
            obj({"reason": STRING, "value": {"type": "integer"}}),
        )
        if check["value"] != int(matches[-1]):
            raise ValueError("Conflicting teacher results.")
        return [n["id"], uid], check["value"]
    return n["id"], int(matches[-1])


def exercise(folder, family, q, slots):
    from moc_two_port_frames import parse, replace

    exercises = {
        # Change the two ports independently. Include equality and an odd output.
        "multiple": [(4, 20), (7, 20), (7, 25)],
        "power_digit": [(3, 6), (7, 6), (7, 3)],
        "BOTH": [(23, 4), (31, 4), (31, 2)],
    }[family]
    proofs = []
    for i, (a, b) in enumerate(exercises):
        changed = replace(q, slots, (a, b))
        assert parse(changed)[0] == parse(q)[0]
        uid, y = worked(folder, "worked-" + str(i), changed)
        if family == "BOTH":
            predictions = dict(
                BOTH=a + a * b,
                second=a * b,
                difference=a * b - a,
                first=a,
                add=a + b,
                extra=a * (b + 2),
                reversed=b * (a + 1),
            )
        else:
            predictions = outcomes(family, a, b)
        proofs.append(
            dict(question=changed, predictions=predictions, observed=y, uid=uid)
        )
    ok = set.intersection(
        *[
            {k for k, v in p["predictions"].items() if v == p["observed"]}
            for p in proofs
        ]
    )
    if ok != {family}:
        raise ValueError("Interventions did not distinguish the requested result.")
    opposite = folder.parent / ("opposite-" + family)
    opposite.mkdir(exist_ok=True)
    # A label can ignore the requested target. Require the amount
    # for a different goal on the boundary itself, never a class name.
    cid, result = worked(opposite, "counterexample", contrast(family))
    if result != {"BOTH": 55, "power_digit": 6, "multiple": 32}[family]:
        raise ValueError("Teacher failed the different-result contrast.")
    return dict(checks=proofs, contrast=cid)


def claim(text, money):
    clean = text.strip().replace("**", "")
    if not clean:
        return None
    if money:
        # The first highlighted exact whole-dollar amount must be the
        # conclusion. Bound cents are outside the trained range.
        amounts = re.findall(
            r"\*\*\$((?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8}))(?:\.00)?\*\*", text
        )
        if not amounts:
            amounts = re.findall(
                r"(?:^|\s)\$((?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8}))(?:\.00)?\.?$",
                clean,
            )
        if not amounts:
            # A final sentence sometimes has a suffix after the amount.
            # Require a unique amount on that line repeated as the result
            # of an explicit equation on a previous line.
            money_value = (
                r"\$((?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8}))(?:\.00)?(?![,\d]|\.\d)"
            )
            lines = clean.splitlines()
            final = re.findall(money_value, lines[-1])
            computed = re.findall(r"=\s*" + money_value, "\n".join(lines[:-1]))
            if len(final) == 1 and final[0] in computed:
                amounts = final
        values = {int(v.replace(",", "")) for v in amounts}
    else:
        # Explicit conclusion on first or last line. Do not treat the
        # last number of an intermediate check as the requested result.
        lines = clean.splitlines()
        values = {
            int(m[1])
            for line in (lines[0], lines[-1])
            if (m := re.search(r"(?:^|\bis |\bin |= *)([0-9]{1,9})\.?$", line.strip()))
        }
    return next(iter(values)) if len(values) == 1 else None


def qualify(item, store, guess):
    from moc_two_port_frames import (
        FAMILIES,
        parse,
        inputs,
        graphkey,
        calculate,
        MONEY_GRAPH,
    )

    if (
        item.get("image_present")
        or item.get("teacher_finish") != "eos"
        or not item.get("teacher_id")
        or guess
        not in ("basic_math", "basic_economics", "integer_expression", "retail")
    ):
        return None
    q = item.get("prompt", "")
    parsed = parse(q)
    if not parsed or store.lookup_execution(parsed[0]):
        return None
    guard, _, money = parsed
    # This path is for unconditional direct numerical requests. Keep extra
    # penalties, comparative ambiguities and non-strict readings out of training.
    if re.search(
        r"\b(?:not|never|excluding|discount|fee|except|tax|only|unless|equal|even|odd|inclusive|more than|times more|roughly|about|explain|prove|example|approximately)\b",
        q,
        re.I,
    ):
        return None
    conf = teacher_configuration()
    if item.get("teacher_adapter", conf["adapter"]) != conf["adapter"] or (
        item.get("teacher_identity") and item["teacher_identity"] != conf
    ):
        return None
    y = claim(item.get("teacher_answer", ""), money)
    if y is None:
        return None
    candidates = {}
    for family in ("BOTH",) if money else FAMILIES[:2]:
        if family != "BOTH" and not store.lookup_execution(graphkey(family)):
            continue
        for i in (0, 1):
            try:
                slots, (a, b) = inputs(parsed, family, i)
                result = (
                    (a + a * b)
                    if family == "BOTH"
                    else calculate(family, a, b, store)[0]
                )
                if result == y and a != b:
                    candidates[(family, str(a), str(b))] = i
            except ValueError:
                continue
    if not candidates:
        return None
    folder = directory(store, q)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder.parent / "qualify.lock", blocking=True):
        if store.lookup_execution(guard):
            return None
        try:
            uid, p = propose(folder, q, money)
            family = p["task"]
            signature = (family, p["first"], p["second"])
            if signature not in candidates:
                return None
            reverse = candidates[signature]
            slots, nums = inputs(parsed, family, reverse)
            proof = exercise(folder, family, q, slots)
            proof.update(
                source=q,
                source_value=y,
                shape=guard["shape"],
                question_uid=item["teacher_id"],
                plan_uid=uid,
                plan=p,
                teacher=conf,
            )
            _save(folder / "qualification.json", proof)
            graph = graphkey(family)
            evidence = dict(
                teacher_request_id=item["teacher_id"],
                source=VERSION,
                proof=contract_id(proof),
                teacher_answer_sha256=sha256(
                    item["teacher_answer"].encode()
                ).hexdigest(),
                source_path=str(folder.relative_to(store.path)),
                graph_contract_id=contract_id(graph),
            )
            if family == "BOTH" and not store.lookup_execution(graph):
                store.admit(
                    graph,
                    [n["op"] for n in MONEY_GRAPH["nodes"]],
                    evidence,
                    graph=MONEY_GRAPH,
                )
            if calculate(family, *nums, store)[0] != y:
                raise ValueError("Incompatible component.")
            remember(
                store.path,
                guard,
                "evaluate",
                graph,
                "price,factor" if money else "integer,integer",
                "dollars" if money else "integer",
            )
            store.admit(
                guard,
                [VERSION, bytes([2 * FAMILIES.index(family) + reverse]).hex()],
                evidence,
            )
            return dict(
                decision="admitted",
                rules=[],
                proposed_domain=guess,
                contract_id=contract_id(guard),
                component=contract_id(graph),
                reason="Verified a new arrangement of two numerical inputs and tested the opposing question.",
            )
        except (ValueError, KeyError) as exc:
            return dict(
                decision="withheld", rules=[], reason=str(exc), proposed_domain=guess
            )
