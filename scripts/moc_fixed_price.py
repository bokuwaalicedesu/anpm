"""Bind a teacher-verified written factor to the existing sum-of-prices pathway."""

from hashlib import sha256
import re
from moc_two_port_frames import BOTH, calculate
from moc_context_links import contract_id

VERSION = "fixed-factor.v1"


def parse(q):
    if (
        not isinstance(q, str)
        or len(q) > 380
        or q.count("$") != 1
        or q.count("?") > 1
        or not re.fullmatch(r"[A-Za-z0-9 .?,'$\s]+", q)
        or len(re.findall(r"[0-9]+", q)) != 1
    ):
        return None
    price = re.search(r"(?<=\$)[1-9][0-9]{0,5}(?![\w])", q)
    if not price or re.search(
        r"\b(?:discount|unless|only|except|less|more|than|extra|fee|tax|roughly|about|not|approximately|explain|instead|half|rounded)\b",
        q,
        re.I,
    ):
        return None
    words = list(re.finditer(r"[A-Za-z]+", q))
    shaped = q[: price.start()] + "@price" + q[price.end() :]
    guard = dict(
        domain="basic_economics",
        policy=VERSION,
        operation="bind_fixed_factor",
        shape=sha256(" ".join(shaped.casefold().split()).encode()).hexdigest(),
    )
    return guard, price, words


def propose(folder, q):
    from moc_count_guard_language import call, STRING, obj

    return call(
        folder,
        "quote",
        "What SINGLE literal word in the problem states the integer MULTIPLIER for the second item's price relative to the first known price? Quote that exact word from the input. Then give the number as a digit. Supply neither answer if the ratio is missing or the question asks something other than the combined price of one of each.",
        q,
        obj(dict(word=STRING, value=STRING)),
    )


def exercise(folder, q, phrase, k):
    from moc_two_port_teacher import worked, contrast

    _, price, words = parse(q)
    matches = [
        (i, m) for i, m in enumerate(words) if m.group().lower() == phrase.lower()
    ]
    if len(matches) != 1:
        raise ValueError("Multiplier has no unique literal evidence.")
    i, word = matches[0]
    if not 1 < k < 100 or i >= 256:
        raise ValueError("Invalid fixed coefficient.")
    tests = []
    for j, x in enumerate([23, 31]):
        changed = q[: price.start()] + str(x) + q[price.end() :]
        uid, y = worked(folder, "price-" + str(j), changed)
        if y != x * (1 + k):
            raise ValueError("Repricing failed.")
        tests.append(dict(uid=uid, price=x, observed=y))
    # Intervene on the proposed factor word too. Preserve the rest of the
    # question. Merely spotting an agreeable word somewhere would be unsafe.
    altered = 3 if k != 3 else 4
    after = q[word.end() :]
    modifier = str(altered) + ("" if re.match(r"\s+times\b", after, re.I) else " times")
    changed = q[: word.start()] + modifier + after
    uid, y = worked(folder, "changed-factor", changed)
    if y != int(price.group()) * (altered + 1):
        raise ValueError("Quoted word did not control the multiplier.")
    tests.append(dict(uid=uid, changed_factor=altered, observed=y))
    opposite = folder.parent / "opposite-BOTH"
    opposite.mkdir(exist_ok=True)
    counter, y = worked(opposite, "counterexample", contrast("BOTH"))
    if y != 55:
        raise ValueError("Single-price contrast failed.")
    return i, dict(tests=tests, opposite=counter)


def qualify(item, store, guess):
    from moc_connected_teacher import teacher_configuration
    from moc_context_links import remember
    from moc_two_port_teacher import directory, claim, propose as label
    from moc_router_cycle import _save, _lock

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
    if not parsed or not store.lookup_execution(BOTH):
        return None
    guard, price, _ = parsed
    if store.lookup_execution(guard):
        return None
    conf = teacher_configuration()
    if item.get("teacher_adapter", conf["adapter"]) != conf["adapter"] or (
        item.get("teacher_identity") and item["teacher_identity"] != conf
    ):
        return None
    source = claim(item.get("teacher_answer", ""), True)
    p = int(price.group())
    if source is None or source % p:
        return None
    k = source // p - 1
    if not 1 < k < 100:
        return None
    folder = directory(store, q)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder.parent / "qualify.lock", blocking=True):
        try:
            uid, plan = label(folder, q, True)
            if plan != dict(task="BOTH", first=str(p), second=str(k)):
                return None
            wid, word = propose(folder, q)
            if word["value"] != str(k):
                raise ValueError("Factor did not agree with the source.")
            i, proof = exercise(folder, q, word["word"], k)
            if calculate("BOTH", p, k, store)[0] != source:
                raise ValueError("Incompatible graph.")
            proof.update(
                source=q,
                plan=uid,
                quote=wid,
                teacher=conf,
                teacher_id=item["teacher_id"],
            )
            _save(folder / "qualification.json", proof)
            gid = contract_id(BOTH)
            evidence = dict(
                teacher_request_id=item["teacher_id"],
                source=VERSION,
                proof=contract_id(proof),
                teacher_answer_sha256=sha256(
                    item["teacher_answer"].encode()
                ).hexdigest(),
                source_path=str(folder.relative_to(store.path)),
                graph_contract_id=gid,
            )
            remember(store.path, guard, "evaluate", BOTH, "price,factor", "dollars")
            store.admit(guard, [VERSION, bytes([i, k]).hex()], evidence)
            return dict(
                decision="admitted",
                rules=[],
                proposed_domain=guess,
                contract_id=contract_id(guard),
                component=gid,
                reason="Repriced both items and independently changed the quoted factor.",
            )
        except (ValueError, KeyError) as exc:
            return dict(
                decision="withheld", rules=[], reason=str(exc), proposed_domain=guess
            )


def handle(prompt, store, run, stage, admission):
    if (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_retail import lib as _retail_lib, raise_retail, take_json
        out = _C.c_void_p()
        rc = _retail_lib().anpm_fixed_price_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 0:
            return False
        if rc < 0:
            raise_retail(ValueError)
        data = take_json(out)
        guard = data["contract"]
        source = data["contract_id"]
        admission(
            "hit",
            "Bind the given price and verify the written factor",
            "ok",
            contract=guard,
            receipt_contract_id=source,
        )
        sd = data["stage"]
        locs = [tuple(x) for x in sd["locations"]]
        stage(
            "relative_price",
            "Sum the known price and the related price",
            "ok",
            {**sd, "locations": locs},
        )
        run.update(
            route="moc",
            accepted=True,
            variant="learned_fixed_factor",
            answer=data["answer"],
            prompt_rows=0,
            decode_rows=0,
            bindings=data["bindings"],
            program=data["program"],
            contract_id=source,
        )
        return True
    parsed = parse(prompt)
    if not parsed:
        return False
    guard, price, words = parsed
    rec = store.lookup_execution(guard)
    if not rec:
        return False
    try:
        tag, code = rec["program"]
        if tag != VERSION or len(code) != 4:
            return False
        i, k = bytes.fromhex(code)
        if i >= len(words) or not 1 < k < 100:
            return False
        p = int(price.group())
        value, program = calculate("BOTH", p, k, store)
    except (ValueError, KeyError, TypeError):
        return False
    source = contract_id(guard)
    roles = dict(known_price=p, multiplier=k)
    admission(
        "hit",
        "Bind the given price and verify the written factor",
        "ok",
        contract=guard,
        receipt_contract_id=source,
    )
    stage(
        "relative_price",
        "Sum the known price and the related price",
        "ok",
        dict(
            roles=roles,
            locations=[price.span(), words[i].span()],
            output=value,
            second_price=p * k,
            graph_contract_id=contract_id(BOTH),
            reader_contract_id=source,
            result_cents=100 * value,
        ),
    )
    run.update(
        route="moc",
        accepted=True,
        variant="learned_fixed_factor",
        answer=f"\u0024{value}.00",
        prompt_rows=0,
        decode_rows=0,
        bindings=roles,
        program=program,
        contract_id=source,
    )
    return True
