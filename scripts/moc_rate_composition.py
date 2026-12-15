"""Compact certificates for crossing already authorized rate statements and questions."""

from base64 import b85encode, b85decode
from hashlib import sha256
import json
import re
import struct
import zlib

from moc_context_links import contract_id, remember
from moc_count_lesson import unit_forms
from moc_three_port_calculus import parse, graph, VERSION as INPUT_POLICY, evaluate
from moc_three_port_induction import labels_ok
from moc_rate_alias import shape

VERSION = "typed-rate-clause-set.v1"
POSTFIX = ("0001200222", "0001240222")
MAX_GROUPS = 8
MAX_ROWS = 24
MAX_BYTES = 200000
KEYS = ("claim", "goal", "duration", "basis", "unit")
HEADER = struct.Struct("<32s5s")


def key(generation):
    return dict(
        domain="basic_math",
        operation="compose_rate_claims",
        policy=VERSION,
        generation=generation,
    )


def read(path):
    return json.loads(path.read_bytes())


def rate(surface):
    if " per " in surface:
        parts = surface.split(" per ")
        return unit_forms(parts[0])[0] + " per " + unit_forms(parts[1])[0]
    return surface


def pieces(text):
    data = parse(text) or shape(text)
    if not data or data[2] != (0, 1, 2):
        return
    key, ports, order, _ = data
    units = [p["unit"] for p in ports]
    if rate(units[0]) != rate(units[1]):
        return
    base = unit_forms(units[2])[0]
    normalized = text
    for i in (2, 1, 0):
        p = ports[i]
        end = p["end"]
        if not p.get("inherited"):
            match = re.match(r" +" + re.escape(units[i]), text[end:])
            if not match:
                return
            end += match.end()
        normalized = normalized[: p["start"]] + "{" + str(i) + "}" + normalized[end:]
    # A claim provides both rates. A separate complete question provides
    # the shared quantity. Preserve all remaining clauses and restrictions.
    if "." not in normalized:
        return
    claim, goal = " ".join(normalized.split()).rsplit(".", 1)
    if "{0}" not in claim or "{1}" not in claim or "{2}" not in goal:
        return
    return dict(
        key=key,
        claim=claim,
        goal=goal.strip(),
        basis=rate(units[0]),
        duration=base,
        ports=ports,
    )


def live(store, row):
    if row["code"] not in POSTFIX or not labels_ok(row["names"]):
        return False
    proc = (store.lookup_execution(graph(bytes.fromhex(row["code"]))) or {}).get(
        "program"
    )
    record = (store.lookup_execution_id(row["source"]) or {}).get("program")
    return proc == [INPUT_POLICY, row["code"]] and record == [
        INPUT_POLICY,
        row["code"],
        row["unit"],
        *row["names"],
    ]


def ground(store, text, contract, receipt, expected):
    f = pieces(text)
    if not f or f["key"] != contract:
        return
    row = {name: f[name] for name in ("claim", "goal", "basis", "duration")}
    row.update(
        source=contract_id(contract),
        code=expected[1],
        unit=expected[2],
        names=expected[3:],
    )
    if not live(store, row):
        return
    rec = store.lookup(contract)
    if rec["program"] != expected or rec["provenance"] != receipt:
        return
    return row


def active_sources(store):
    from moc_three_port_teacher import directory

    root = directory(store, "").parent
    seeds, other = [], []
    for path in sorted(root.glob("*/lesson.json")):
        proof = read(path)
        rows = []
        cues = []
        for frame in proof["frames"]:
            expected = [INPUT_POLICY, frame["code"], frame["unit"], *frame["labels"]]
            row = ground(
                store, frame["prompt"], frame["contract"], proof["origin"], expected
            )
            if row:
                rows.append(row)
                cues.append(frame["condition"])
        if (
            len(rows) == 2
            and len(set(cues)) == 2
            and set(r["code"] for r in rows) == set(POSTFIX)
        ):
            if (
                rows[0]["goal"] == rows[1]["goal"]
                and rows[0]["claim"].count(cues[0]) == 1
                and rows[1]["claim"].count(cues[1]) == 1
                and rows[0]["claim"].replace(cues[0], cues[1]) == rows[1]["claim"]
            ):
                seeds.append(
                    (rows, dict(zip(cues, (r["code"] for r in rows))), proof["origin"])
                )
    for path in sorted(root.glob("*/alias-proof.json")):
        proof = read(path)
        witness = read(path.parent / "amount.json")
        if proof["votes"]["amount"] != witness["native"]["id"]:
            continue
        row = ground(
            store,
            witness["prompt"],
            proof["contract"],
            proof["receipt"],
            proof["program"],
        )
        if row:
            other.append(row)
    return seeds, other


def safe_question(row, cohort):
    # Bind the pair as a grammatical plural. Do not admit names, explicit
    # single-actor requests or demands for a different physical output unit.
    text = row["goal"]
    words = re.findall("[A-Za-z]+", text)
    if len(words) > 16 or not set(words) & {"they", "them"}:
        return False
    if any(w != w.lower() for w in words[1:]) or set(words) & {
        "his",
        "her",
        "he",
        "she",
        "one",
        "former",
        "latter",
        "first",
        "second",
        "last",
    }:
        return False
    blocked = set()
    for peer in cohort:
        for name in peer["names"][:2]:
            blocked.update(w.lower() for w in name.split() if len(w) > 1)
        blocked.update(unit_forms(peer["unit"]))
        blocked.update(unit_forms(peer["duration"]))
        blocked.add(peer["basis"].split("/")[0])
    return not blocked.intersection(w.lower() for w in words)


def probes(store, seed, candidate, shared_folder):
    from moc_rate_alias import checked

    amount = unit_forms(candidate["duration"])[1]
    rate_text = candidate["basis"]
    if " per " in rate_text:
        a, b = rate_text.split(" per ")
        rate_text = unit_forms(a)[1] + " per " + b
    ids = []
    for i, row in enumerate(seed):
        form = row["claim"] + ". " + candidate["goal"]
        prompt = form.format("4 " + rate_text, "11 " + rate_text, "5 " + amount)
        source = pieces(prompt)
        if not source:
            raise ValueError("Unrecognized cross-check.")
        expected = evaluate(bytes.fromhex(row["code"]), source["ports"])
        name = sha256(prompt.encode()).hexdigest()
        uid, reply = checked(shared_folder, name, prompt)
        accepted = set(unit_forms(candidate["unit"]))
        if "/" in candidate["basis"]:
            accepted.add(candidate["basis"].split("/")[0])
        if reply["unit"] not in accepted or reply["value"] != str(expected):
            raise ValueError("Teacher disagreed on a borrowed goal or rate.")
        ids.append(uid)
    return ids


def validate(group):
    if not 3 <= len(group) <= MAX_ROWS:
        return False
    seed = group[:2]
    if (
        set(r["code"] for r in seed) != set(POSTFIX)
        or seed[0]["goal"] != seed[1]["goal"]
    ):
        return False
    if len({r["duration"] for r in group}) != 1:
        return False
    if len({r["source"] for r in group}) != len(group):
        return False
    for row in group:
        if (
            row["code"] not in POSTFIX
            or not labels_ok(row["names"])
            or not safe_question(row, group)
            or len(re.findall(r"\{[01]\}", row["claim"])) != 2
            or row["goal"].count("{2}") != 1
        ):
            return False
        if (
            not re.fullmatch(r"[a-z]{2,20}", row["unit"])
            or not re.fullmatch(r"[a-z]{2,20}", row["duration"])
            or row["unit"] == row["duration"]
        ):
            return False
        for peer in group:
            if peer["basis"] == row["basis"] and peer["unit"] != row["unit"]:
                return False
            if peer["claim"] == row["claim"] and (
                peer["code"] != row["code"] or peer["names"] != row["names"]
            ):
                return False
    return True


def compile_groups(store):
    from moc_three_port_teacher import directory

    evidence = store.path / VERSION / directory(store, "").parent.name
    evidence.mkdir(parents=True, exist_ok=True)
    groups = []
    checks = {}
    teacher = None
    seeds, aliases = active_sources(store)
    if len(seeds) > MAX_GROUPS:
        raise ValueError("Too many incompatible groups.")
    for seed, cues, origin in seeds:
        units = {row["unit"] for row in seed}
        rows = list(seed)
        # Prefer the common goal, which can witness a change of physical
        # unit before any other goal refers to that unit.
        goals = sorted(
            aliases, key=lambda x: (x["goal"] != seed[0]["goal"], x["source"])
        )
        for row in goals:
            if len(rows) == MAX_ROWS:
                break
            if not live(store, row):
                raise ValueError("A supporting contract changed.")
            if row["duration"] != seed[0]["duration"] or not safe_question(
                row, rows + [row]
            ):
                continue
            signs = [
                sign
                for cue, sign in cues.items()
                if re.search(r"\b" + re.escape(cue) + r"\b", row["claim"])
            ]
            if signs and signs != [row["code"]]:
                continue
            if row["goal"] != seed[0]["goal"] and (
                not signs or row["unit"] not in units
            ):
                continue
            # Both source readings must still work with this precise goal
            # and spelling, including the first witness of a new unit.
            checks[row["source"]] = probes(store, seed, row, evidence)
            units.add(row["unit"])
            rows.append(row)
        if len(rows) <= 2:
            continue
        if not validate(rows):
            raise ValueError("Incompatible or actor-specific clauses.")
        teacher = origin["teacher_request_id"]
        groups.append(rows)
    return groups, checks, teacher


def encode(groups):
    if not 1 <= len(groups) <= MAX_GROUPS:
        raise ValueError("Unsupported rate groups.")
    out = bytearray([len(groups)])
    for group in groups:
        if not validate(group):
            raise ValueError("Invalid clause group.")
        out.append(len(group))
        for row in group:
            source = bytes.fromhex(row["source"])
            if len(source) != 32:
                raise ValueError("Invalid contract ID.")
            out.extend(HEADER.pack(source, bytes.fromhex(row["code"])))
            for v in [row[k] for k in KEYS] + row["names"]:
                raw = v.encode("ascii")
                if not 0 < len(raw) <= 768:
                    raise ValueError("Invalid clause length.")
                out.extend(struct.pack("<H", len(raw)))
                out.extend(raw)
    if len(out) > MAX_BYTES:
        raise ValueError("Certificate exceeds the size budget.")
    return b85encode(zlib.compress(out, 9)).decode("ascii")


def decode(text):
    if not isinstance(text, str) or len(text) > MAX_BYTES * 2:
        raise ValueError("Invalid rate certificate.")
    try:
        obj = zlib.decompressobj()
        raw = obj.decompress(b85decode(text.encode("ascii")), MAX_BYTES + 1)
        if not obj.eof or obj.unused_data or len(raw) > MAX_BYTES:
            raise ValueError("Invalid packed rate data.")
        i = 0

        def take(n):
            nonlocal i
            if i + n > len(raw):
                raise ValueError("Incomplete certificate.")
            part = raw[i : i + n]
            i += n
            return part

        def string():
            n = struct.unpack("<H", take(2))[0]
            if not 0 < n <= 768:
                raise ValueError("Invalid clause length.")
            return take(n).decode("ascii")

        groups = []
        size = take(1)[0]
        if not 1 <= size <= MAX_GROUPS:
            raise ValueError("Invalid group count.")
        for _ in range(size):
            rows = []
            length = take(1)[0]
            if not 3 <= length <= MAX_ROWS:
                raise ValueError("Invalid clause count.")
            for _ in range(length):
                source, code = HEADER.unpack(take(HEADER.size))
                row = {k: string() for k in KEYS}
                row.update(
                    source=source.hex(),
                    code=code.hex(),
                    names=[string() for j in range(3)],
                )
                rows.append(row)
            if not validate(rows):
                raise ValueError("Incompatible clauses.")
            groups.append(rows)
        if i != len(raw):
            raise ValueError("Extra data.")
    except (struct.error, zlib.error, UnicodeError) as exc:
        raise ValueError("Invalid rate certificate.") from exc
    return groups


def latest(store):
    result = None
    for gen in range(65):
        context = key(gen)
        row = store.lookup_execution(context)
        if row is None:
            return result
        program = row.get("program") or []
        if len(program) != 2 or program[0] != VERSION:
            raise ValueError("Invalid rate certificate generation.")
        result = (context, program)
    raise ValueError("Rate certificate generation limit reached.")


def publish(store):
    from moc_router_cycle import _lock, _save

    folder = store.path / VERSION
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder / "release.lock", blocking=True):
        groups, checks, teacher = compile_groups(store)
        if not groups:
            return dict(decision="withheld", reason="No related, verified statements.")
        text = encode(groups)
        if decode(text) != groups:
            raise ValueError("Packed rate claims did not round-trip.")
        prior = latest(store)
        if prior:
            if text == prior[1][1]:
                return dict(decision="verified", contract_id=contract_id(prior[0]))
            old = decode(prior[1][1])
            if any(not any(all(x in g for x in p) for g in groups) for p in old):
                raise ValueError("The new cohort would discard earlier evidence.")
        generation = prior[0]["generation"] + 1 if prior else 0
        if generation > 63:
            raise ValueError("Automatic rate certificate budget reached.")
        contract = key(generation)
        proof = dict(
            teacher_request_id=teacher,
            check_count=len(checks) * 2,
            group_count=len(groups),
            validation="Common units and numerical outcomes with the same question applied under opposing conditions.",
        )
        _save(
            folder / f"group-{generation}.json",
            dict(groups=groups, checks=checks, proof=proof),
        )
        for term in POSTFIX:
            remember(
                store.path,
                contract,
                "evaluate",
                graph(bytes.fromhex(term)),
                "a,b,c",
                "quantity",
            )
        store.admit(contract, [VERSION, text], proof)
        return dict(
            decision="admitted",
            certificate_bytes=len(b85decode(text)),
            checks=checks,
            contract_id=contract_id(contract),
            generation=generation,
        )


def extend(store, lesson):
    if lesson["decision"] != "admitted":
        return lesson
    try:
        status = publish(store)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # A missed opportunity to share clauses does not invalidate the
        # already qualified individual binding.
        status = dict(decision="withheld", reason=str(exc))
    return dict(lesson, composition_reader=status)


def match(store, groups, frame):
    matches = []
    for rows in groups:
        if rows[0]["duration"] != frame["duration"]:
            continue
        readings = [r for r in rows if r["claim"] == frame["claim"]]
        goals = [r for r in rows if r["goal"] == frame["goal"]]
        units = [r for r in rows if r["basis"] == frame["basis"]]
        if not (readings and goals and units):
            continue
        # Validate every active endpoint, including the two opposed anchors.
        if not all(live(store, r) for r in rows):
            return None
        matches.append((readings[0], goals[0], units[0]))
    return matches[0] if len(matches) == 1 else None


def handle(prompt, store, run, stage, admission):
    if not hasattr(store, "lookup_execution_id"):
        return False
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_rate_composition_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 0:
            return False
        if rc == 1:
            apply_serve(take_json(out), run, stage, admission)
            return True
    frame = pieces(prompt)
    if not frame:
        return False
    try:
        selected = latest(store)
        if not selected:
            return False
        context, program = selected
        result = match(store, decode(program[1]), frame)
        if result is None:
            return False
        statement, question, measurement = result
        code = bytes.fromhex(statement["code"])
        target = graph(code)
        output = evaluate(code, frame["ports"])
    except (ValueError, TypeError, KeyError, OSError):
        return False
    unit = unit_forms(measurement["unit"])[int(output != 1)]
    roles = {
        tag: dict(label=name, **p)
        for tag, name, p in zip("abc", statement["names"], frame["ports"])
    }
    admission(
        "hit",
        "Matched complete statement, checked question and rate units",
        "ok",
        contract=context,
        receipt_contract_id=contract_id(context),
    )
    stage(
        "three_port_expression",
        "Compose a verified statement, question and unit",
        "ok",
        dict(
            roles=roles,
            output=output,
            unit=unit,
            postfix=code.hex(),
            graph_contract_id=contract_id(target),
            grounds=dict(
                claim=statement["source"],
                goal=question["source"],
                rate_units=measurement["source"],
            ),
        ),
    )
    run.update(
        route="moc",
        accepted=True,
        variant="three_port_expression",
        answer=f"{output} {unit}",
        prompt_rows=0,
        decode_rows=0,
        program=[INPUT_POLICY, code.hex()],
        bindings=roles,
        contract_id=contract_id(context),
    )
    return True
