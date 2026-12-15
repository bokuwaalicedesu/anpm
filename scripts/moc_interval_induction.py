"""Lift a teacher's additive duration equation; bind a complete, independently qualified prompt."""

from collections import Counter
from hashlib import sha256
import itertools
import json
import re

from moc_count_lesson import unit_forms
from moc_context_links import contract_id, remember
from moc_receipt_algebra import encode, run as calculate

VERSION = "duration-remainder.v1"
GRAPH = dict(domain="basic_math", operation="two_period_remainder", policy=VERSION)
FRAME = dict(domain="basic_math", operation="duration_roles", policy=VERSION)
# All written numbers must be durations of one explicit, inflectable unit.
TERM = re.compile(
    r"(?<![\w.\-+])(0|[1-9][0-9]{0,5})(?:-| +)([a-z]{2,20})\b", re.I | re.ASCII
)
DIGITS = re.compile(r"\d+")
ALPHABET = re.compile(r"[A-Za-z0-9 .,?'!\-\s]{30,650}\Z")
EQUATION = re.compile(
    r"(?<![\w.\-+*/])(\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*=\s*(\d+)(?!\w|\.\d)"
)
SUM_FORM = re.compile(
    r"(?<![\w.\-+*/])(\d+)\s*-\s*\(\s*(\d+)\s*\+\s*(\d+)\s*\)\s*=\s*(\d+)(?!\w|\.\d)"
)


def frame(q):
    if not isinstance(q, str) or not q.strip().endswith("?") or q.count("?") != 1:
        return
    if not ALPHABET.fullmatch(q) or len(DIGITS.findall(q)) != 3:
        return
    mentions = list(TERM.finditer(q))
    if len(mentions) != 3 or any(
        q[: m.start()].rstrip().endswith("-") for m in mentions
    ):
        return
    names = {unit_forms(m[2].lower()) for m in mentions}
    if len(names) != 1:
        return
    forms = names.pop()
    # Hold the complete context fixed. Only the three numbers, casing and
    # singular/plural inflections in those three positions can vary.
    surface = TERM.sub(lambda m: "#" + ("-" if "-" in m[0] else " ") + forms[0], q)
    slug = " ".join(surface.lower().split())
    key = {**FRAME, "form": sha256(slug.encode()).hexdigest(), "unit": forms[0]}
    slots = [
        dict(start=m.start(1), end=m.end(1), value=int(m[1]), unit=m[2].lower())
        for m in mentions
    ]
    return key, slots, forms


def _duration_shape(prompt):
    if not prompt or not isinstance(prompt, str) or not prompt.strip().endswith("?"):
        return
    from moc_interval_binding import shape

    return shape(prompt)


def substitute(prompt, values):
    slots = _duration_shape(prompt)[1]
    for slot, value in reversed(list(zip(slots, values))):
        prompt = prompt[: slot["start"]] + str(value) + prompt[slot["end"] :]
    return prompt


def supported_code(code):
    """Only single-use, signed affine functions of three named positions."""
    if len(code) != 5 or sorted(k for k in code if k < 32) != [0, 1, 2]:
        return False
    if any(k not in (0, 1, 2, 32, 33) for k in code):
        return False
    try:
        return [calculate(code, [int(i == j) for i in range(3)]) for j in range(3)] == [
            1,
            -1,
            -1,
        ]
    except ValueError:
        return False


def literal(source, prompt):
    parsed = frame(prompt)
    if not parsed or not isinstance(source, str) or len(source) > 4000:
        return
    key, slots, forms = parsed
    values = [port["value"] for port in slots]
    written = source.replace("−", "-").replace("**", "")
    matches = [
        (m, kind)
        for kind, pattern in enumerate((EQUATION, SUM_FORM))
        for m in pattern.finditer(written)
    ]
    if len(matches) != 1:
        return
    m, kind = matches[0]
    before = written[: m.start()].rstrip()
    after = written[m.end() :].lstrip()
    if before.endswith(("-", "+", "/", "*", "=", "^")) or after.startswith(
        ("-", "+", "/", "*", "=", "^")
    ):
        return
    a, b, c, y = map(int, m.groups())
    if (
        min(a, b, c) <= 0
        or Counter([a, b, c]) != Counter(values)
        or y < 0
        or a - b - c != y
    ):
        return
    conclusions = [int(x[1]) for x in TERM.finditer(written) if x[2].lower() in forms]
    if not conclusions or conclusions[-1] != y:
        return
    # Equal subtrahends can produce two port assignments, but always the
    # same coefficients. Preserve the teacher's operation order.
    possible = [
        p
        for p in itertools.permutations(range(3))
        if [values[i] for i in p] == [a, b, c]
    ]
    if len({p[0] for p in possible}) != 1:
        return
    x, p, r = ("v0",), ("v1",), ("v2",)
    tree = (
        ("subtract", x, ("add", p, r)) if kind else ("subtract", ("subtract", x, p), r)
    )
    code = encode(tree)
    assert supported_code(code)
    return code, possible[0], y


def apply(code, perm, slots):
    if len(perm) != 3 or sorted(perm) != [0, 1, 2] or not supported_code(code):
        return
    values = [slots[i]["value"] for i in perm]
    if min(values) <= 0 or values[0] < values[1] + values[2]:
        return
    return int(calculate(code, values))


def handle(prompt, store, run, stage, admission):
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_interval_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 0:
            return False
        if rc == 1:
            apply_serve(take_json(out), run, stage, admission)
            return True
    parsed = _duration_shape(prompt)
    if parsed is None:
        return False
    key, slots, forms = parsed
    try:
        binding = (store.lookup_execution(key) or {}).get("program", [])
        if len(binding) != 2 or binding[0] != VERSION:
            return False
        numeric = (store.lookup_execution(GRAPH) or {}).get("program", [])
        if len(numeric) != 2 or numeric[0] != VERSION:
            return False
        perm = bytes.fromhex(binding[1])
        positive = len(perm) == 4 and perm[-1] == 1
        if positive:
            perm = perm[:3]
        code = bytes.fromhex(numeric[1])
        number = apply(code, perm, slots)
        if positive and number == 0:
            return False
    except (TypeError, ValueError):
        return False
    if number is None:
        return False
    roles = {name: slots[i] for name, i in zip(("whole", "used_a", "used_b"), perm)}
    unit = forms[0 if number == 1 else 1]
    admission(
        "hit",
        "Bind a whole duration and two disjoint intervals",
        "ok",
        contract=key,
        receipt_contract_id=contract_id(key),
    )
    stage(
        "duration_equation",
        "Use the shared numerical graph on the three bound durations",
        "ok",
        dict(
            roles=roles,
            postfix=code.hex(),
            output=number,
            unit=unit,
            graph_contract_id=contract_id(GRAPH),
        ),
    )
    run.update(
        route="moc",
        accepted=True,
        variant="learned_interval",
        answer=str(number) + " " + unit,
        prompt_rows=0,
        decode_rows=0,
        program=numeric,
        bindings=roles,
        contract_id=contract_id(key),
    )
    return True


def teacher_directory(item, store):
    from moc_connected_teacher import teacher_configuration

    identity = sha256(
        json.dumps(teacher_configuration(), sort_keys=True).encode()
    ).hexdigest()
    return (
        store.path
        / "duration-teaching-v1"
        / identity
        / sha256(item["prompt"].encode()).hexdigest()
    )


def worked(folder, label, q):
    from moc_connected_teacher import (
        request_teacher,
        teacher_configuration,
        valid_meter,
    )
    from moc_ram_guard import require_headroom
    from moc_router_cycle import _save

    instruction = (
        "Solve this problem carefully. Show the calculation. If there is insufficient information, "
        "say so. If there is one answer, end on the separate line RESULT = <integer>."
    )
    path = folder / (label + ".json")
    if path.exists():
        saved = json.loads(path.read_bytes())
        if (saved["instruction"], saved["prompt"]) != (instruction, q):
            raise ValueError("Probe changed.")
        out = saved["native"]
    else:
        require_headroom()
        out = request_teacher(
            [dict(role="system", content=instruction), dict(role="user", content=q)],
            max_tokens=1300,
        )
        _save(path, dict(instruction=instruction, prompt=q, native=out))
    if (
        out.get("teacher_identity") != teacher_configuration()
        or not valid_meter(out)
        or out.get("finish_reason") != "eos"
        or not out.get("id")
    ):
        raise ValueError("No complete metered teacher proof for " + label)
    answer = out["answer"].replace("**", "")
    # Some completions concatenate the last two result lines. Split these
    # markers and still require that every terminal assertion agrees.
    answer = re.sub(r"(?<=\d)(?=RESULT\s*=)", r"\n", answer, flags=re.I)
    result = re.search(r"(?:^|\n)\s*RESULT\s*=\s*([0-9]{1,6})\s*[.]?\s*$", answer, re.I)
    conclusions = re.findall(r"^\s*RESULT\s*=\s*([0-9]+)\s*\.?$", answer, re.I | re.M)
    if not result or any(text.strip().rstrip(".") != result[1] for text in conclusions):
        raise ValueError("No unambiguous final integer for " + label)
    return int(result[1]), out["id"]


def verify(folder, prefix, q, code, perm, original):
    from moc_count_guard_language import call, obj

    goal = (
        "time outside both periods",
        "combined duration of both periods",
        "whole duration",
        "individual period",
        "not a duration",
        "unclear",
    )
    relation = (
        "successive, disjoint durations",
        "overlapping durations",
        "unknown",
        "other",
    )
    audit_id, a = call(
        folder,
        prefix + "-roles",
        "Read the whole question. Identify only the quantity being ASKED and the relationship "
        "between the two smaller time periods. For an ambiguous or incomplete problem use unclear.",
        q,
        obj(
            dict(
                goal=dict(type="string", enum=list(goal)),
                periods=dict(type="string", enum=list(relation)),
            )
        ),
    )
    if a != {"goal": goal[0], "periods": relation[0]}:
        raise ValueError(
            "The source question or relationship is unsupported: " + str(a)
        )
    checks = []
    witnesses = (
        [(84, 18, 27), (95, 18, 27), (84, 26, 27), (84, 18, 21), (52, 26, 26)]
        if original
        else [(61, 13, 25), (76, 24, 17)]
    )
    positive = prefix == "link"
    if positive:
        # Returning after a break can require a positive gap. Additional
        # linked wordings exclude zero unless separately established.
        witnesses[-1] = (71, 26, 26)
    for i, (whole, left, right) in enumerate(witnesses):
        values = [None] * 3
        for num, idx in zip((whole, left, right), perm):
            values[idx] = num
        prompt = substitute(q, values)
        # Independent finite reference by cardinality of the uncovered indices.
        expected = len(
            set(range(whole)) - set(range(left)) - set(range(left, left + right))
        )
        if apply(code, perm, _duration_shape(prompt)[1]) != expected:
            raise ValueError("The program disagrees with the duration partition.")
        suffix = "-positive" if positive and i == 4 else ""
        actual, uid = worked(folder, prefix + "-worked" + str(i) + suffix, prompt)
        if actual != expected:
            raise ValueError("Teacher disagreed on changed operands at " + str(i))
        checks.append(dict(id=uid, prompt=prompt, result=actual))
    opposite = (
        checks[0]["prompt"]
        + " Instead, what is the combined duration of the two specified periods?"
    )
    result, uid = worked(folder, prefix + "-opposite", opposite)
    if (
        result != sum(witnesses[0][1:])
        or result == checks[0]["result"]
        or frame(opposite)
    ):
        raise ValueError("Opposite goal did not separate.")
    return dict(
        audit_id=audit_id,
        checks=checks,
        opposite=dict(id=uid, prompt=opposite, result=result),
    )


def _variants(folder, q):
    from moc_count_guard_language import call, obj, STRING

    uid, data = call(
        folder,
        "variants",
        "Rewrite the problem three ways. Use natural and different phrasing. Preserve exactly "
        "the three durations as digits followed immediately by their unit in EACH question. "
        "Keep the same goal and subject. Do not give any answer or additional numbers.",
        q,
        obj({"short": STRING, "plain": STRING, "reordered": STRING}),
    )
    if all(not frame(text) or frame(text)[0] == frame(q)[0] for text in data.values()):
        # A constrained format can elicit literal copies. One non-JSON
        # authoring pass is permitted, still subject to the same checks.
        from moc_connected_teacher import (
            request_teacher,
            teacher_configuration,
            valid_meter,
        )
        from moc_ram_guard import require_headroom
        from moc_router_cycle import _save

        system = (
            "Create two NEW, SHORT story problems inspired by this one. "
            "Use different sentence structures. Change the activity and the person. "
            "Use exactly the same three numbers written as digits, explicitly naming the unit "
            "after every number. Keep the same calculation and ask ONE question per problem. "
            "Do not solve them. Give two lines labeled Q1: and Q2:."
        )
        f = folder / "alternate-author.json"
        if f.is_file():
            raw = json.loads(f.read_bytes())
            if raw["prompt"] != q or raw["instruction"] != system:
                raise ValueError("Changed alternate author.")
            n = raw["native"]
        else:
            require_headroom()
            n = request_teacher(
                [dict(role="system", content=system), dict(role="user", content=q)],
                max_tokens=1400,
            )
            _save(f, dict(prompt=q, instruction=system, native=n))
        if (
            n.get("teacher_identity") != teacher_configuration()
            or not valid_meter(n)
            or n.get("finish_reason") != "eos"
        ):
            raise ValueError("No complete authoring response.")
        uid = n["id"]
        for label, line in re.findall(
            r"(?m)^\s*Q([12]):\s*(.+)$", n["answer"].replace("**", "")
        ):
            data["neutral" + label] = line
    return uid, data


def qualify(item, store, guess):
    if (
        item.get("image_present")
        or not item.get("teacher_id")
        or item.get("teacher_finish") not in ("eos", "stop")
    ):
        return None
    q = item.get("prompt")
    if _duration_shape(q) is None:
        return None
    from moc_router_cycle import _save, _lock
    from moc_connected_teacher import teacher_configuration

    config = teacher_configuration()
    if item.get("teacher_adapter", config["adapter"]) != config["adapter"]:
        return None
    if item.get("teacher_identity") and item["teacher_identity"] != config:
        return None
    from moc_interval_binding import reuse

    linked = reuse(item, store, guess)
    if linked is not None:
        return linked
    result = literal(item.get("teacher_answer"), q)
    if not result:
        return None
    key, slots, forms = frame(q)
    if store.lookup_execution(key):
        return None
    code, perm, y = result
    folder = teacher_directory(item, store)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder / "learner.lock", blocking=True):
        try:
            initial = verify(folder, "source", q, code, perm, True)
        except ValueError as e:
            return dict(
                decision="withheld", rules=[], reason=str(e), proposed_domain=guess
            )
        frames = [dict(prompt=q, contract=key, perm=perm, proof=initial)]
        declines = {}
        try:
            author, drafts = _variants(folder, q)
        except ValueError as e:
            declines["author"] = str(e)
            author, drafts = None, {}
        values = [slot["value"] for slot in slots]
        for name, text in drafts.items():
            other = frame(text)
            if (
                not other
                or other[2] != forms
                or any(other[0] == r["contract"] for r in frames)
            ):
                declines[name] = (
                    "Duplicate frame or no complete set of same-unit durations."
                )
                continue
            assigned = [port["value"] for port in other[1]]
            candidate = next(
                (
                    order
                    for order in itertools.permutations(range(3))
                    if [assigned[i] for i in order] == [values[i] for i in perm]
                ),
                None,
            )
            if candidate is None or apply(code, candidate, other[1]) != y:
                declines[name] = "The quantities changed."
                continue
            try:
                proof = verify(folder, name, text, code, candidate, False)
            except ValueError as e:
                declines[name] = str(e)
                continue
            frames.append(
                dict(prompt=text, contract=other[0], perm=candidate, proof=proof)
            )
        record = dict(
            teacher_id=item["teacher_id"],
            teacher_identity=config,
            source_equation=item["teacher_answer"],
            postfix=code.hex(),
            rewrite_author=author,
            frames=frames,
            withheld=declines,
        )
        _save(folder / "proof.json", record)
        # Tagged slot records are tiny. The numerical record is shared and
        # never overwritten by a rewrite. All proofs are separate from RAM.
        receipt = dict(
            teacher_request_id=item["teacher_id"],
            evidence=folder.name,
            validation="visible equation, signed roles, substitutions and opposite goal",
        )
        old = store.lookup_execution(GRAPH)
        if old:
            previous = old.get("program") or []
            if (
                len(previous) != 2
                or previous[0] != VERSION
                or not supported_code(bytes.fromhex(previous[1]))
            ):
                raise ValueError("Incompatible numerical graph.")
        else:
            store.admit(GRAPH, [VERSION, code.hex()], receipt)
        # Publish the original last so a retry can finish after interruption.
        for f in reversed(frames):
            lang, program = f["contract"], [VERSION, bytes(f["perm"]).hex()]
            old = store.lookup_execution(lang)
            if old and old["program"] != program:
                raise ValueError(
                    "A teacher proposal conflicts with an earlier duration binding."
                )
            remember(
                store.path, lang, "evaluate", GRAPH, "whole,used_a,used_b", "duration"
            )
            if not old:
                store.admit(lang, program, receipt)
        return dict(
            decision="admitted",
            rules=[],
            proposed_domain=guess,
            contract_id=contract_id(key),
            component=contract_id(GRAPH),
            frames=len(frames),
            withheld=declines,
            reason="Verified a duration remainder with ordered operands and the opposite goal.",
        )
