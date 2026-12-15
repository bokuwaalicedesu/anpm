"""Teach a signed duration binding to an existing numerical pathway."""

from collections import Counter
from hashlib import sha256
import re

from moc_count_lesson import unit_forms
from moc_context_links import contract_id, remember
import moc_interval_induction as duration


def shape(q):
    found = duration.frame(q)
    if found:
        return found
    if not isinstance(q, str) or not q.strip().endswith("?") or q.count("?") != 1:
        return
    if not duration.ALPHABET.fullmatch(q) or len(duration.DIGITS.findall(q)) != 3:
        return
    mentions = list(duration.TERM.finditer(q))
    if len(mentions) != 3 or any(
        q[: m.start()].rstrip().endswith("-") for m in mentions
    ):
        return
    units = [unit_forms(m[2].lower()) for m in mentions]
    # A single different word after a number may stand for an omitted unit.
    # Treat it as a *literal* and require teacher evidence in both directions.
    if len(set(units)) != 2:
        return
    forms = Counter(units).most_common()[0][0]
    ports = []
    key_text = q
    for m, u in reversed(list(zip(mentions, units))):
        slot = dict(start=m.start(1), end=m.end(1), value=int(m[1]), unit=m[2].lower())
        if u != forms:
            if "-" in m[0]:
                return
            slot.update(
                unit=forms[1], implied=True, tail=m[2], phrase=m[0], tail_end=m.end()
            )
        ports.insert(0, slot)
        key_text = key_text[: m.start(1)] + "#" + key_text[m.end(1) :]
    key = {
        **duration.FRAME,
        "scope": "elliptical-unit.v1",
        "unit": forms[0],
        "form": sha256(" ".join(key_text.lower().split()).encode()).hexdigest(),
    }
    return key, ports, forms


def same_unit_proof(folder, q, terms, forms):
    from moc_count_guard_language import call, obj, STRING

    odd = [s for s in terms if s.get("implied")]
    if not odd:
        return {}
    (port,) = odd
    if q.count(port["phrase"]) != 1:
        raise ValueError("Unit antecedent not unique.")
    system = (
        "Look at the occurrence OF THE QUOTED FRAGMENT in context. Does it state "
        "a physical unit explicitly, implicitly inherit the same stated unit as the "
        "other two durations, or leave its unit unclear? Return just that unit and reading."
    )
    schema = obj(
        dict(
            unit=STRING,
            reading=dict(type="string", enum=["explicit", "inherited", "unclear"]),
        )
    )
    # Contrast with an explicit, physically different unit.
    contrary = "seconds" if "seconds" not in forms else "minutes"
    fragment = str(port["value"]) + " " + contrary
    reverse = q[: port["start"]] + fragment + q[port["tail_end"] :]
    pair = [
        ("inherited", q, port["phrase"], forms),
        ("explicit", reverse, fragment, unit_forms(contrary)),
    ]
    evidence = {}
    for tag, text, quote, names in pair:
        question = text + '\nFragment: "' + quote + '"'
        uid, read = call(folder, "unit-" + tag, system, question, schema)
        # Presence of a particular spelling in the exact source span is
        # mechanically decidable. The teacher supplies the physical unit.
        present = quote.split()[-1].lower() in names
        if (
            present != (tag == "explicit")
            or read["reading"] == "unclear"
            or read["unit"].strip().lower() not in names
        ):
            raise ValueError(
                "Could not distinguish the inherited unit from a different, explicitly stated unit."
            )
        evidence[tag] = dict(id=uid, read=read, literal=present)
    isolated = (
        q[: port["start"]] + str(port["value"]) + " " + forms[1] + q[port["tail_end"] :]
    )
    if duration.frame(isolated) is None:
        raise ValueError("Cannot explicitly bind the inherited unit.")
    values = [s["value"] for s in terms]
    values[values.index(max(values))] += 7
    prompt = duration.substitute(isolated, values)
    actual, uid = duration.worked(folder, "unit-expanded", prompt)
    if actual != 2 * max(values) - sum(values):
        raise ValueError("Unit expansion changed the requested duration.")
    evidence["expanded"] = dict(id=uid, prompt=prompt, value=actual)
    return evidence


def reuse(item, store, guess):
    q = item["prompt"]
    parsed = shape(q)
    if not parsed:
        return
    key, ports, forms = parsed
    numeric = (store.lookup_execution(duration.GRAPH) or {}).get("program", [])
    if (
        store.lookup_execution(key)
        or len(numeric) != 2
        or numeric[0] != duration.VERSION
    ):
        return
    code = bytes.fromhex(numeric[1])
    if not duration.supported_code(code):
        return
    total = max(range(3), key=lambda i: ports[i]["value"])
    order = [total, *(i for i in range(3) if i != total)]
    y = duration.apply(code, order, ports)
    if y is None or y == 0:
        return
    # An incidental numerical match nominates a candidate. The teacher must
    # independently reproduce the dependence on each individual variable.
    answer = (item.get("teacher_answer") or "").replace("**", "")
    reported = [
        int(m[1]) for m in duration.TERM.finditer(answer) if m[2].lower() in forms
    ]
    if (reported and reported[-1] != y) or (
        not reported and answer.strip().rstrip(".") != str(y)
    ):
        return
    from moc_router_cycle import _save, _lock

    folder = duration.teacher_directory(item, store)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder / "learner.lock", blocking=True):
        try:
            unit = same_unit_proof(folder, q, ports, forms)
            proof = duration.verify(folder, "link", q, code, order, True)
        except ValueError as e:
            return dict(
                decision="withheld", rules=[], reason=str(e), proposed_domain=guess
            )
        receipt = dict(
            teacher_request_id=item["teacher_id"],
            evidence=folder.name,
            validation="single-unit agreement, independent substitutions and opposite goal",
        )
        _save(
            folder / "binding.json",
            dict(
                prompt=q,
                teacher=item["teacher_id"],
                proof=proof,
                unit=unit,
                contract=key,
                graph=contract_id(duration.GRAPH),
                ports=order,
            ),
        )
        remember(
            store.path,
            key,
            "evaluate",
            duration.GRAPH,
            "whole,used_a,used_b",
            "duration",
        )
        store.admit(key, [duration.VERSION, bytes([*order, 1]).hex()], receipt)
        return dict(
            decision="admitted",
            rules=[],
            proposed_domain=guess,
            contract_id=contract_id(key),
            component=contract_id(duration.GRAPH),
            frames=1,
            reason="Verified a new complete duration binding to the existing numerical graph.",
        )
