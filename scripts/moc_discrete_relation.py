"""Offline two-input integer programs. Only a stored, verified reader enables them."""

from base64 import b85decode, b85encode
import json
import re
import zlib

from moc_context_links import contract_id
from moc_ram import encode

VERSION = "discrete-integer-language.v1"
# Postfix on exact integers. One byte per node, operands are the top of the stack.
# a, b, 1, 10, subtract, floor-divide, multiply, modular exponentiation.
PROGRAMS = {
    "multiple": bytes([1, 2, 4, 0, 5, 0, 6]),
    "power_digit": bytes([0, 1, 3, 7]),
}
PORTS = {
    "multiple": ("divisor", "exclusive_limit"),
    "power_digit": ("base", "exponent"),
}
INTEGER = r"(?:0|[1-9][0-9]{0,8})"


def key(family):
    return dict(domain="integer_expression", policy=VERSION, operation=family)


def pack(family, vocab):
    return [
        VERSION,
        PROGRAMS[family].hex(),
        b85encode(zlib.compress(encode(vocab), 9)).decode("ascii"),
    ]


def unpack(family, program):
    if (
        len(program) != 3
        or program[:2] != [VERSION, PROGRAMS[family].hex()]
        or len(program[2]) > 16384
    ):
        raise ValueError("Unsupported integer reader.")
    raw = zlib.decompressobj()
    vocab = json.loads(raw.decompress(b85decode(program[2]), 32768))
    required = (
        {"MAX", "LIMIT", "STEP"}
        if family == "multiple"
        else {"DIGIT", "POSITION", "POWER"}
    )
    if (
        not raw.eof
        or raw.unused_data
        or not isinstance(vocab, dict)
        or set(vocab) != required
    ):
        raise ValueError("Incomplete integer reader.")
    for terms in vocab.values():
        if (
            not isinstance(terms, list)
            or len(terms) > 120
            or any(
                not isinstance(t, str) or not re.fullmatch(r"[a-z]+(?: [a-z]+){0,6}", t)
                for t in terms
            )
        ):
            raise ValueError("Invalid reader terms.")
    return vocab


def evaluate(family, code, a, b):
    if (
        code != PROGRAMS[family]
        or not (0 <= a < 10**9 and 0 < b < 10**9)
        or (family == "multiple" and not 0 < a < b)
    ):
        raise ValueError("Unsupported operands or operation.")
    stack = []
    for node in code:
        if node < 4:
            stack.append((a, b, 1, 10)[node])
        elif node == 7:
            modulus, exponent = stack.pop(), stack.pop()
            stack.append(pow(stack.pop(), exponent, modulus))
        else:
            right, left = stack.pop(), stack.pop()
            stack.append(
                left - right
                if node == 4
                else left // right
                if node == 5
                else left * right
            )
    return stack[0]


def plausibility(prompt):
    if not isinstance(prompt, str) or len(prompt) > 180:
        return False
    numbers = re.findall(r"[0-9]+", prompt)
    return len(numbers) == 2 and all(re.fullmatch(INTEGER, n) for n in numbers)


def oneof(phrases):
    return (
        "(?:"
        + "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
        + ")"
        if phrases
        else "(?!)"
    )


def bind(family, vocab, prompt):
    if not plausibility(prompt):
        return None
    q = " ".join(prompt.casefold().split())
    if q[-1] in "?.":
        q = q[:-1].rstrip()
    # Math-mode delimiters must pair. Leave stray punctuation to fail full matching.
    q = re.sub(r"\$([0-9^{} ]+)\$|\\\(([0-9^{} ]+)\\\)", lambda m: m[1] or m[2], q)
    q = re.sub(r"\^ *\{([0-9]+)\}", r"^\1", q)
    ask = r"(?:(?:what(?:'s| is)?|which(?: is)?|find|give(?: me)?|tell me|show me|determine|calculate|choose|pick|select|name|return) )?"
    the = r"(?:the )?"
    if family == "multiple":
        # Each property takes its OWN operand. Neither word proximity nor
        # sorting input values is a substitute for this attachment.
        unit = r"(?:(?:positive |whole )?(?:number|integer|value)s? )?"
        adj = oneof(vocab["MAX"])
        div = oneof(vocab["STEP"]) + r" (?P<a>" + INTEGER + ")"
        cap = oneof(vocab["LIMIT"]) + r" (?P<b>" + INTEGER + ")"
        link = r"(?:(?:that |which )?(?:is |are )?(?:a )?)"
        patterns = [
            ask + the + adj + " " + unit + link + div + " " + link + cap,
            ask + the + adj + " " + unit + link + cap + " " + link + div,
            r"(?:among|of|from) (?:all )?"
            + the
            + unit
            + link
            + div
            + " "
            + link
            + cap
            + r",? "
            + ask
            + the
            + adj
            + r"(?: one)?",
            ask + the + unit + link + cap + " " + link + div + r" is " + the + adj,
            ask + the + unit + link + div + " " + link + cap + r" is " + the + adj,
        ]
    else:
        expr = (
            r"(?P<a>"
            + INTEGER
            + r")(?: *\^ *| "
            + oneof(vocab["POWER"])
            + r" )(?P<b>"
            + INTEGER
            + r")"
        )
        place = oneof(vocab["POSITION"])
        want = "(?:" + oneof(vocab["DIGIT"]) + r"|digit in " + the + place + r")"
        patterns = [
            ask + the + want + r" (?:of|in|for) " + expr,
            r"(?:in|for) " + expr + r",? " + ask + the + want,
            r"(?:what|which) digit (?:is|appears) in "
            + the
            + place
            + r" (?:of|in) "
            + expr,
            r"(?:in|for) "
            + expr
            + r",? (?:what|which) digit (?:is|appears) in "
            + the
            + place,
        ]
    pairs = {
        (int(m["a"]), int(m["b"])) for form in patterns if (m := re.fullmatch(form, q))
    }
    if len(pairs) != 1:
        return None
    a, b = pairs.pop()
    if b <= 0 or (family == "multiple" and not 0 < a < b):
        return None
    return a, b


def handle(prompt, store, run, stage, admission):
    if (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_relations import lib as _rel_lib, raise_relations, take_json
        out = _C.c_void_p()
        rc = _rel_lib().anpm_discrete_relation_serve(
            str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out)
        )
        if rc == 0:
            return False
        if rc < 0:
            raise_relations(ValueError)
        data = take_json(out)
        cid = data["contract_id"]
        contract = data["admission"]["contract"]
        admission(
            "hit",
            "Bind the complete integer question to the verified inputs",
            "ok",
            contract=contract,
            receipt_contract_id=cid,
        )
        stage(
            "discrete_equation",
            "Evaluate the ordered integer operations",
            "ok",
            dict(
                roles=data["bindings"],
                postfix=data["program"][1],
                output=int(data["answer"]),
                graph_contract_id=cid,
            ),
        )
        run.update(
            route="moc",
            accepted=True,
            variant="learned_integer_relation",
            answer=str(data["answer"]),
            prompt_rows=0,
            decode_rows=0,
            program=data["program"][:2],
            bindings=data["bindings"],
            contract_id=cid,
        )
        return True
    if not plausibility(prompt):
        return False
    readings = []
    for family in PROGRAMS:
        record = store.lookup_execution(key(family))
        if not record:
            continue
        try:
            prog = record["program"]
            pair = bind(family, unpack(family, prog), prompt)
            if pair:
                readings.append(
                    (
                        family,
                        prog,
                        pair,
                        evaluate(family, bytes.fromhex(prog[1]), *pair),
                    )
                )
        except (TypeError, ValueError, KeyError, zlib.error):
            return False
    if len(readings) != 1:
        return False
    family, prog, pair, result = readings[0]
    roles = dict(zip(PORTS[family], pair))
    cid = contract_id(key(family))
    admission(
        "hit",
        "Bind the complete integer question to the verified inputs",
        "ok",
        contract=key(family),
        receipt_contract_id=cid,
    )
    stage(
        "discrete_equation",
        "Evaluate the ordered integer operations",
        "ok",
        dict(roles=roles, postfix=prog[1], output=result, graph_contract_id=cid),
    )
    run.update(
        route="moc",
        accepted=True,
        variant="learned_integer_relation",
        answer=str(result),
        prompt_rows=0,
        decode_rows=0,
        program=prog[:2],
        bindings=roles,
        contract_id=cid,
    )
    return True
