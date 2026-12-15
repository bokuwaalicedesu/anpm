"""Exact wording guards point to a numerical graph. No answer text is stored."""

from hashlib import sha256
import re
from moc_context_links import contract_id
from moc_discrete_relation import PROGRAMS, PORTS, key, unpack, evaluate
from moc_teacher_graph import pack, execute

VERSION = "typed-two-port.v1"
BOTH = dict(
    domain="basic_economics", operation="total_of_related_prices", policy=VERSION
)
FAMILIES = ["multiple", "power_digit", "BOTH"]
MONEY_GRAPH = pack(("add", ("base",), ("multiply", ("base",), ("rate",))))
NUM = re.compile(
    r"(?<![a-z0-9+.-])(?:0|[1-9][0-9]{0,8})(?:st|nd|rd|th)?(?![a-z0-9]|\.[0-9])",
    re.I | re.ASCII,
)


def suffix(n):
    return (
        "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    )


def parts(slot):
    raw = slot.group().casefold()
    ordinal = raw[-1].isalpha()
    n = int(raw[:-2] if ordinal else raw)
    if ordinal and not raw.endswith(suffix(n)):
        raise ValueError("Incorrect ordinal.")
    return n, ordinal


def parse(q):
    if not isinstance(q, str) or len(q) > 380 or len(re.findall(r"[0-9]+", q)) != 2:
        return None
    if not re.fullmatch(r"[A-Za-z0-9 .?,'$^{}\s]+", q):
        return None
    money = q.count("$") == 1
    if ("$" in q and not money) or q.count("?") > 1:
        return None
    slots = list(NUM.finditer(q))
    if len(slots) != 2:
        return None
    try:
        shaped = NUM.sub(lambda m: "@o" if parts(m)[1] else "@n", q)
    except ValueError:
        return None
    if money and "$@n" not in shaped:
        return None
    signature = sha256(" ".join(shaped.casefold().split()).encode()).hexdigest()
    guard = dict(
        domain="basic_economics" if money else "integer_expression",
        policy=VERSION,
        operation="bind_pair",
        shape=signature,
    )
    return guard, slots, money


def replace(q, slots, pair):
    for m, n in sorted(zip(slots, pair), reverse=True, key=lambda mn: mn[0].start()):
        q = q[: m.start()] + str(n) + (suffix(n) if parts(m)[1] else "") + q[m.end() :]
    return q


def inputs(parsed, family, reverse):
    _, tokens, money = parsed
    if (family == "BOTH") != money:
        raise ValueError("Currency mismatch.")
    slots = tokens[::-1] if reverse else tokens
    (a, ao), (b, bo) = map(parts, slots)
    if (
        ao
        or (bo and family != "power_digit")
        or (money and not slots[0].string[: slots[0].start()].endswith("$"))
    ):
        raise ValueError("Port types mismatch.")
    if money and not (0 < a < 1000000 and 1 < b < 100):
        raise ValueError("Unsupported price or factor.")
    return slots, (a, b)


def graphkey(family):
    return BOTH if family == "BOTH" else key(family)


def calculate(family, a, b, store):
    proof = store.lookup_execution(graphkey(family))
    if not proof:
        raise ValueError("Missing numerical pathway.")
    if family == "BOTH":
        if proof.get("graph") != MONEY_GRAPH:
            raise ValueError("Incompatible numerical graph.")
        _, result = execute(proof["graph"], dict(base=a, rate=b, unit="dollars"))
        return int(result), proof["program"]
    unpack(family, proof["program"])
    return evaluate(family, PROGRAMS[family], a, b), proof["program"][:2]


def handle(q, store, run, stage, admission):
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(q, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_two_port_serve(str(store.path).encode("utf-8"), q.encode("utf-8"), _C.byref(out))
        if rc == 0:
            return False
        if rc == 1:
            apply_serve(take_json(out), run, stage, admission)
            return True
    parsed = parse(q)
    if not parsed:
        return False
    guard = parsed[0]
    reader = store.lookup_execution(guard)
    if not reader:
        return False
    import zlib

    try:
        tag, code = reader["program"]
        if tag != VERSION or not re.fullmatch("0[0-5]", code):
            return False
        n = int(code, 16)
        family = FAMILIES[n // 2]
        slots, (a, b) = inputs(parsed, family, n % 2)
        value, prog = calculate(family, a, b, store)
    except (KeyError, TypeError, ValueError, zlib.error):
        return False
    target = contract_id(graphkey(family))
    money = family == "BOTH"
    ports = ("known_price", "multiplier") if money else PORTS[family]
    roles = dict(zip(ports, (a, b)))
    origin = contract_id(guard)
    admission(
        "hit",
        "Use a verified connection from wording to ordered graph inputs",
        "ok",
        contract=guard,
        receipt_contract_id=origin,
    )
    stage(
        "relative_price" if money else "discrete_equation",
        "Calculate with two new quantities on the shared pathway",
        "ok",
        dict(
            roles=roles,
            locations=[m.span() for m in slots],
            graph_contract_id=target,
            reader_contract_id=origin,
            output=value,
            **(
                {"result_cents": 100 * value, "second_price": b * a}
                if money
                else {"postfix": prog[1]}
            ),
        ),
    )
    run.update(
        route="moc",
        accepted=True,
        variant="learned_port_binding",
        answer=f"\u0024{value}.00" if money else str(value),
        prompt_rows=0,
        decode_rows=0,
        bindings=roles,
        program=prog,
        contract_id=origin,
    )
    return True
