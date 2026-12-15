"""Background teaching for bounded, two-input integer relations."""

from collections import defaultdict
from hashlib import sha256
import json
import random
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import STRING, call, obj
from moc_router_cycle import _lock, _save

VERSION = "discrete-integer-language.v1"
ROLES = {
    "MAX": "Select the greatest integer satisfying the constraints.",
    "STEP": "Require divisibility by the number immediately following the phrase.",
    "LIMIT": "The number immediately following the phrase is a STRICT upper bound. Equality forbidden.",
    "DIGIT": "Return only the rightmost decimal digit (zero through nine).",
    "POWER": "Raise the first quantity to the power specified by the following quantity.",
}
FAMILIES = {"multiple": ("MAX", "STEP", "LIMIT"), "power_digit": ("DIGIT", "POWER")}
APPLICATIONS = {
    "MAX": "From eligible values 4, 8 and 12 choose 12.",
    "STEP": "For parameter 7 allow 14 and 21 because the answer has to be divisible by 7.",
    "LIMIT": "For boundary 20 accept 19 but reject 20 and 21.",
    "DIGIT": "For 1234 return just 4.",
    "POWER": "For 2 followed by 3 compute 8.",
}


def directory(store):
    return store.path / VERSION / contract_id(teacher_configuration())


def identify(folder, prompt):
    instruction = (
        "Identify the complete requested output. multiple means the greatest integer divisible by one "
        "number and STRICTLY LESS than a second number. power_digit means the SINGLE rightmost "
        "base-ten digit of one integer raised to another integer. Other questions, additional constraints, "
        "ambiguity or missing operands require OTHER. Give the first input (divisor or base) "
        "and second input (exclusive limit or exponent) in mathematical order. No solution."
    )
    return call(
        folder,
        "family",
        instruction,
        prompt,
        obj(
            {
                "task": {"type": "string", "enum": [*FAMILIES, "OTHER"]},
                "first": STRING,
                "second": STRING,
            }
        ),
    )


def words(folder, family, prompt):
    """Every accepted phrase needs both an author and a consequence check."""
    roles = FAMILIES[family]
    assignments = defaultdict(list)

    def offer(text, role, author):
        text = " ".join(text.casefold().split())
        if re.fullmatch(r"[a-z]+(?:[ '-][a-z]+){0,5}", text):
            assignments[text].append((role, author))

    # A compact model often solves the example even in a vocabulary
    # question. Separate the prompts and ask judges to classify the
    # actual source fragments, including informative prepositions.
    from moc_purchase_local_facts import FUNCTION

    for part in re.findall(r"[a-z]+(?: [a-z]+)*", prompt.casefold()):
        chunk = part.split()
        for i, start in enumerate(chunk):
            if start in FUNCTION | {"what", "which"}:
                continue
            for j in range(i + 1, min(len(chunk), i + 3) + 1):
                offer(
                    " ".join(chunk[i:j]), "SOURCE", sha256(prompt.encode()).hexdigest()
                )
    for key in roles:
        for view, register in enumerate(
            ["ordinary casual English", "school textbook and worksheet English"]
        ):
            author, entries = call(
                folder,
                f"terms-{key}-{view}",
                "Provide different synonyms. Output only the phrase for each field. "
                "Do not write questions, solve problems, or repeat the prompt. Use no numbers.",
                "I need twelve short, varied English phrases conveying this precise meaning: "
                + ROLES[key]
                + " Use the shortest phrases people use, including prepositions if applicable. Write in "
                + register
                + ".",
                obj({f"w{i}": STRING for i in range(12)}),
            )
            for phrase in entries.values():
                offer(phrase, key, author)
    negative, expressions = call(
        folder,
        "alternatives",
        "Give eight short phrases which would CHANGE "
        "the operation, comparison or output in this problem. No numbers.",
        prompt,
        obj({f"n{i}": STRING for i in range(8)}),
    )
    for phrase in expressions.values():
        offer(phrase, "OTHER", negative)
    records = {p: dict(authors=v, votes=[]) for p, v in assignments.items()}
    for view, meaning in enumerate([ROLES, APPLICATIONS]):
        texts = sorted(records)
        random.Random(view).shuffle(texts)
        instructions = (
            "Assign each English fragment to its precise mathematical meaning. "
        )
        instructions += (
            "Ambiguous/incomplete, opposite or merely related meanings are OTHER. "
        )
        instructions += "\n".join(f"{key}: {meaning[key]}" for key in roles)
        choice = {"type": "string", "enum": [*roles, "OTHER"]}
        for i in range(0, len(texts), 7):
            block = {f"p{j}": w for j, w in enumerate(texts[i : i + 7])}
            reviewer, verdict = call(
                folder,
                f"readings-{view}-{i}",
                instructions,
                json.dumps(block),
                obj({name: choice for name in block}),
            )
            for name, fragment in block.items():
                records[fragment]["votes"].append((verdict[name], reviewer))
    for entry in records.values():
        votes = {role for role, _ in entry["votes"]}
        authors = {role for role, _ in entry["authors"]}
        accepted = len(votes) == 1 and ("SOURCE" in authors or votes == authors)
        entry["role"] = next(iter(votes)) if accepted else "OTHER"
    _save(folder / "accepted-words.json", records)
    return {
        key: sorted(p for p, r in records.items() if r["role"] == key) for key in roles
    }


def power_connectors(folder):
    uid, proposals = call(
        folder,
        "connectors",
        "Fill in the blank with a few words, no numbers. Vary the phrase.",
        "In '2 ___ 7' what short English connecting words would mean exponentiation, 2^7? "
        "The number in words always comes AFTER the connector. Provide six variants.",
        obj({f"p{i}": STRING for i in range(6)}),
    )
    phrases = sorted(
        {
            p.strip().lower()
            for p in proposals.values()
            if re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+){0,5}", p.strip())
        }
    )
    if not phrases:
        return []
    accepted = set(phrases)
    for i, (base, exponent) in enumerate(((2, 5), (4, 3))):
        prompts = {f"p{k}": f"{base} {p} {exponent}" for k, p in enumerate(phrases)}
        _, answers = call(
            folder,
            f"connectors-apply-{i}",
            "Calculate the integer value of each expression. Output -1 when unclear.",
            json.dumps(prompts),
            obj({k: {"type": "integer"} for k in prompts}),
        )
        accepted.intersection_update(
            p for k, p in enumerate(phrases) if answers[f"p{k}"] == base**exponent
        )
    return sorted(accepted)


def checked_inputs(folder, prompt, family, positions):
    """Changed operands separate strict and inclusive bounds, order and digit."""
    probes = {
        "multiple": [(4, 20), (7, 25), (3, 18)],
        "power_digit": [(3, 6), (7, 3), (2, 4)],
    }
    records = []
    for i, pair in enumerate(probes[family]):
        q = prompt
        for loc, n in sorted(zip(positions, pair), reverse=True):
            q = q[: loc[0]] + str(n) + q[loc[1] :]
        uid, data = call(
            folder,
            "amount-" + str(i),
            "Solve this arithmetic problem exactly. Pay attention to the boundary and requested output. Return just the integer.",
            q,
            obj({"answer": {"type": "integer"}}),
        )
        records.append(dict(uid=uid, pair=pair, question=q, value=data["answer"]))
    return records


def position_words(folder):
    _, names = call(
        folder,
        "position-names",
        "You are describing place values in a primary-school textbook.",
        "List eight possible names for the POSITION or column of 7 in the decimal integer 8427. "
        "Describe its location in words, two or three words per entry. Do not include numerals.",
        obj({f"t{i}": STRING for i in range(8)}),
    )
    options = sorted(
        {
            phrase.strip().lower()
            for phrase in names.values()
            if re.fullmatch(r"[A-Za-z]+(?:[' ]+[A-Za-z]+){1,3}", phrase.strip())
        }
    )
    passed = set(options)
    for value in (3605, 8594):
        if not options:
            break
        queries = {f"q{i}": p for i, p in enumerate(options)}
        # The contrast requires location, not just the last number in a series.
        queries["control"] = "tens place"
        _, answers = call(
            folder,
            "position-check-" + str(value),
            "For each location in this single decimal number, give the actual digit there or -1 if ambiguous.",
            str(value) + " " + json.dumps(queries),
            obj({k: {"type": "integer"} for k in queries}),
        )
        if answers["control"] != value // 10 % 10:
            return []
        passed.intersection_update(
            p for i, p in enumerate(options) if answers[f"q{i}"] == value % 10
        )
    return sorted(passed)


def compile_terms(family, by_role, connectors=(), positions=()):
    """Extract grammatical heads from doubly witnessed spans. Negative polarity
    can never license a positive reading, even if all teacher votes agree.
    """
    out = defaultdict(set)
    veto = re.compile(
        r"\b(?:not|no|nor|never|or|equal\w*|inclus\w*|exceed\w*|least|lowest|smallest|second|nearest|first|left\w*|tens|hundreds)\b"
    )
    if family == "multiple":
        for text in by_role["MAX"]:
            m = re.fullmatch(
                r"(?:(?:\w+ )?the )?([a-z]+)(?: (?:whole |allowed )?(?:integer|number|value))?",
                text,
            )
            if m and not veto.search(text):
                out["MAX"].add(m[1])
        for text in by_role["STEP"]:
            # Require a noun or property immediately followed by its preposition.
            m = re.fullmatch(r"(?:is )?(?:a )?([a-z]+) (of|by)", text)
            if m and not veto.search(text):
                out["STEP"].add(" ".join(m.groups()))
                if m[2] == "of" and not m[1].endswith("s"):
                    out["STEP"].add(m[1] + "s of")
        for text in by_role["LIMIT"]:
            # Restrict comparators to explicitly strict descriptions. The
            # threshold can itself be a multiple, so an inclusive synonym
            # breaks the relation even if it solved the source question.
            m = re.fullmatch(
                r"(?:(?:must )?(?:stay|be|remain) )?strictly ([a-z]+(?: than)?)", text
            )
            if m and not veto.search(text):
                out["LIMIT"].update([m[1], "strictly " + m[1]])
    else:
        for text in by_role["DIGIT"]:
            m = re.fullmatch(r"([a-z]+ (?:decimal )?digit)(?: of)?", text)
            if (
                m
                and not veto.search(text)
                and m[1] not in ("a digit", "the digit", "decimal digit")
            ):
                out["DIGIT"].add(m[1])
        for text in positions:
            m = re.fullmatch(r"([a-z]+) (place|position|column)", text)
            if m and not veto.search(text):
                out["POSITION"].add(text)
                out["DIGIT"].add(m[1] + " digit")
        out["POWER"].update(connectors)
    return {
        role: sorted(out[role])
        for role in (
            ("DIGIT", "POSITION", "POWER")
            if family == "power_digit"
            else FAMILIES[family]
        )
    }


def outcomes(family, a, b):
    from moc_discrete_relation import PROGRAMS, evaluate

    matching = {family: evaluate(family, PROGRAMS[family], a, b)}
    if family == "multiple":
        matching.update(
            inclusive=b // a * a,
            above=(b // a + 1) * a,
            remainder=b % a,
            quotient=b // a,
        )
    else:
        matching.update(
            tens=pow(a, b, 100) // 10, last_two=pow(a, b, 100), swapped=pow(b, a, 10)
        )
    return matching


def nominate(folder, prompt, y, operands, plan, uid):
    from moc_discrete_relation import pack, unpack, bind

    family = plan["task"]
    requested = [plan["first"], plan["second"]]
    if sorted(requested) != sorted(n.group() for n in operands):
        raise ValueError("Teacher did not identify both source quantities.")
    pair = tuple(map(int, requested))
    ordered = operands if requested[0] == operands[0].group() else operands[::-1]
    source = dict(question=prompt, pair=pair, value=y, uid=uid)
    if outcomes(family, *pair)[family] != y:
        raise ValueError("Teacher answer disagrees with the proposed operation.")
    checks = [source] + checked_inputs(
        folder, prompt, family, [n.span() for n in ordered]
    )
    fits = None
    for trial in checks:
        values = outcomes(family, *trial["pair"])
        trial["predictions"] = values
        survivors = {name for name, value in values.items() if value == trial["value"]}
        fits = survivors if fits is None else fits.intersection(survivors)
    if fits != {family}:
        raise ValueError("Changed inputs did not uniquely identify the operation.")
    terms = words(folder, family, prompt)
    extra = (
        (power_connectors(folder), position_words(folder))
        if family == "power_digit"
        else ()
    )
    vocab = compile_terms(family, terms, *extra)
    program = pack(family, vocab)
    if unpack(family, program) != vocab or any(
        bind(family, vocab, m["question"]) != m["pair"] for m in checks
    ):
        raise ValueError("The reader did not recover every source port in order.")
    # Independent anti-examples are rejection tests only. They never add a
    # successful reading. Check misleading members of each taught category.
    negatives = ["Do not " + prompt, prompt + " Also explain.", prompt + " Include 42."]
    if family == "multiple":
        for cap in (
            "at most",
            "less than or equal to",
            "not exceeding",
            "above",
            "over",
            "more than",
            "greater than",
            "at least",
            "up to",
            "less",
            "near",
            "after",
        ):
            negatives.append("What is the largest multiple of 4 " + cap + " 20?")
        for target in ("smallest", "minimum", "second largest", "least", "nearest"):
            negatives.append("What is the " + target + " multiple of 4 below 20?")
    else:
        for target in (
            "digit",
            "tens digit",
            "second digit",
            "leading digit",
            "first digit",
            "number",
            "last two digits",
        ):
            negatives.append("Find the " + target + " of 3^6.")
    if any(bind(family, vocab, q) is not None for q in negatives):
        raise ValueError("A non-equivalent instruction was accepted.")
    return program, dict(
        source_and_probes=checks,
        adverse=negatives,
        terms=vocab,
        selected_program=program,
        teacher=teacher_configuration(),
    )


def qualify(item, store, guess):
    """Use completed answers on ordinary misses, even after a prose-domain vote."""
    from moc_discrete_relation import PROGRAMS, plausibility, key, evaluate

    q = item.get("prompt", "")
    if (
        item.get("image_present")
        or item.get("teacher_finish") != "eos"
        or not item.get("teacher_id")
        or not plausibility(q)
    ):
        return None
    # Require an exact unsigned integer as the final visible result.
    m = re.search(
        r"(?:^|\s)(?:\*\*)?(0|[1-9][0-9]{0,8})(?:\*\*)?\.?\s*$",
        item.get("teacher_answer", ""),
    )
    if not m:
        return None
    y = int(m[1])
    operands = list(re.finditer(r"[0-9]+", q))
    a, b = map(lambda n: int(n.group()), operands)
    possible = set()
    for family, code in PROGRAMS.items():
        if store.lookup_execution(key(family)):
            continue
        for pair in ((a, b), (b, a)):
            try:
                if evaluate(family, code, *pair) == y:
                    possible.add(family)
            except ValueError:
                continue
    if not possible:
        return None
    config = teacher_configuration()
    if item.get("teacher_adapter", config["adapter"]) != config["adapter"] or (
        item.get("teacher_identity") and item["teacher_identity"] != config
    ):
        return None
    folder = directory(store) / sha256(q.encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(folder.parent / "learner.lock", blocking=True):
        try:
            uid, plan = identify(folder, q)
            family = plan["task"]
            if family not in possible or store.lookup_execution(key(family)):
                return None
            program, proof = nominate(folder, q, y, operands, plan, uid)
        except (ValueError, KeyError) as exc:
            return dict(
                decision="withheld", rules=[], proposed_domain=guess, reason=str(exc)
            )
        proof.update(
            teacher_request_id=item["teacher_id"],
            teacher_answer_sha256=sha256(item["teacher_answer"].encode()).hexdigest(),
        )
        _save(folder / "qualification.json", proof)
        evidence = {
            field: proof[field]
            for field in ("teacher_request_id", "teacher_answer_sha256")
        }
        evidence.update(
            proof=contract_id(proof),
            source=VERSION,
            source_path=str(folder.relative_to(store.path)),
        )
        store.admit(key(family), program, evidence)
        return dict(
            decision="admitted",
            rules=[],
            proposed_domain=guess,
            contract_id=contract_id(key(family)),
            reason="Verified ordered integer inputs and a single formula against changed quantities and opposing instructions.",
        )
