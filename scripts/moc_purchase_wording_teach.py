"""Induce positive purchase bindings from teacher-labeled utterances and counterfactual controls."""

import json
from pathlib import Path
import re

from moc_admission import ram_admission_store
from moc_connected_teacher import teacher_configuration
from moc_induced_program import evaluate
from moc_induced_teaching import IDENTIFIER, TEXT, _observe, _schema, active_records
from moc_purchase_wording import FOLDER, VERSION, MONEY, _digest, _tokens, build_patterns, matches, signature
from moc_ram import RamAdmissions, encode
from moc_ram_guard import guarded_training
from moc_router_cycle import _lock, _save

NUMBER = {"type": "integer"}
BLOCKED = frozenset(
    "discount discounted tax taxable unless except excluding excluded negative not never free fee fees euro euros rebate coupon additional another shipping refunds refundable".split()
)
GEN_COUNT = 10
CHUNK = 3


def _messages(task, body):
    return [
        {"role": "system", "content": task},
        {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
    ]


def _source(store, graph_id):
    row = next((r for r in active_records(store) if r["id"] == graph_id), None)
    if not row or row["output_port"] != "quantity":
        raise ValueError("A verified quantity producer is required")
    result = json.loads(
        (store.path / "example-induction-v1" / "jobs" / row["lesson_id"] / "result.json").read_bytes()
    )
    if result["source_id"] != row["source_id"]:
        raise ValueError("Quantity source changed")
    quote = result["source_check"]["per_unit_quote"]
    nouns = {"item", "piece"}
    words = re.findall("[a-z]+", quote.lower())
    if words:
        nouns.add(words[-1].removesuffix("s"))
    return row, nouns


def _generation(seed, alias):
    instruction = (
        "A user gave this previously unfamiliar wording. Invent ten structurally different, clear natural requests "
        "for the same intended purchase total. Use the exact counted-unit name supplied. Use Arabic digits and a USD "
        "price with a dollar sign. Price ONE INDIVIDUAL LOOSE ITEM. Do not give an answer. Vary the vocabulary and "
        "clause order independently: a terse receipt instruction; a shopper asking a clerk; a short calculation "
        "request; two statements and a question; two separately ordered price-first prompts; spoken conversational "
        "requests; a first-person budget question; and one single-sentence order total. In at least half, give the "
        "unit-price statement, counted purchase and final question as three independently meaningful clauses. "
        "Keep each question under 32 words. No taxes, discounts, fees or other arithmetic."
    )
    return _messages(instruction, dict(previous_wording=seed, counted_unit=alias)), _schema(
        {f"q{i}": TEXT for i in range(GEN_COUNT)}
    )


STYLES = (
    "terse",
    "formal",
    "conversational",
    "checkout",
    "budget",
    "receipt",
    "list",
    "fronted",
    "polite",
    "telegraphic",
    "first_person",
    "shop_clerk",
)


def _role_query(role, alias):
    formats = {
        "count": "Write twelve alternate purchase quantity clauses. Every clause contains exactly '6 "
        + alias
        + "' as the counted phrase. No price and no question. Vary the surrounding verbs "
        "and pronouns. Include some bare noun phrases and prepositional constructions.",
        "price": "Write twelve alternate unit-price clauses. Every clause contains exactly '$2.35' as the price "
        "of ONE individual loose item. Explicitly mention the word item in each. Omit any container, "
        "purchase count or final question. Use distinct word orders, prepositions, verbs and adjectives. "
        "Some clauses should begin with the currency amount and some should end with it.",
        "question": "Write twelve different ways to request the monetary purchase subtotal. The product, "
        "quantity and price will occupy other clauses. Do not include amounts or name the purchased unit. "
        "Vary between whole questions, short noun phrases and imperative verbs that can take the "
        "counted object in a following clause. Do not ask for a per-item price.",
    }
    system = (
        "You design a diverse language curriculum for a parser. Each JSON field has a different style "
        "named by its key. Make all strings distinct, without commentary or answers. "
        "Each must be short, preferably two to eight words."
    )
    return _messages(system, formats[role]), _schema({k: TEXT for k in STYLES})


def _role_examples(observe, alias):
    columns = {r: observe("role-" + r, _role_query(r, alias)) for r in ("count", "price", "question")}
    combinations = []
    for i, style in enumerate(STYLES):
        # Each role is tested in an actual full request and matched price-basis contrast.
        parts = [columns[r][style].strip().strip(" .!?,:;") for r in ("count", "price", "question")]
        order = ((0, 1, 2), (1, 0, 2), (2, 0, 1))[i % 3]
        combinations.append(". ".join(parts[j] for j in order) + "?")
    return combinations


def _scaffold_queries(observe, prompt, aliases):
    """Change one role at a time so a bad price candidate cannot discredit a valid question."""
    from moc_purchase_wording import _part
    from itertools import groupby

    # Preserve the original tokens including numbers and USD decimals in the scaffolding.
    pieces = [" ".join(group) for sep, group in groupby(_tokens(prompt), lambda t: t in ".,;:?!") if not sep]
    request, shape = signature(prompt, aliases)
    roles = [_part(segment) for segment in shape]
    if len(shape) != 3 or set(roles) != {"count", "price", "question"}:
        raise ValueError("Independent role teaching needs a complete three-clause witness")
    frame = dict(zip(roles, pieces, strict=True))
    form = ("polite", "declarative", "short", "cashier", "imperative", "customer", "informal", "reordered")
    instructions = {
        "count": "Express that a single customer buys exactly "
        + str(request.count)
        + " "
        + request.alias
        + ". Every alternative MUST include that exact digit and named unit. Use different common verbs "
        "and different word order. Use an unqualified purchase; omit conditions, shipping, and destinations.",
        "price": "Separately express the statement that every single loose item costs $2.35. Each wording must use "
        "the exact text '$2.35' and the word 'item'. Grammatically express the price basis unambiguously. "
        "Vary the linking verb and place the amount in different positions. Do not write a question.",
        "question": "Ask what money the purchaser owes for this purchase. Give eight different short final questions "
        "or imperatives without a product name or a price. Use different common words for the amount owed "
        "and different verbs. Avoid the term 'subtotal'; it was overrepresented in the earlier round.",
    }
    result = []
    for role in ("count", "price", "question"):
        given = _messages(
            "You teach a language learner by varying ONLY ONE part of a purchase request. "
            "Give original idiomatic English, one short phrase for each different style. Avoid duplicates.",
            dict(role=role, existing_wording=frame[role], assignment=instructions[role]),
        )
        proposals = observe("scaffold-" + role, (given, _schema({k: TEXT for k in form})))
        for value in proposals.values():
            raw = {**frame, role: value.strip().strip(" .!?,:;")}
            result.append(". ".join(raw[r] for r in roles) + "?")
    return result


def _variant(prompt, aliases, end_nouns, count):
    bound = signature(prompt, aliases)
    if not bound or set(_tokens(prompt)) & BLOCKED:
        return None
    pattern = re.compile(
        r"\b(?:" + "|".join(re.escape(w) + "s?" for w in sorted(end_nouns) if w) + r")\b", re.I
    )
    if not pattern.search(prompt):
        return None
    # Replace printed numeric slots only; the verified producer supplies the conversion.
    # Use deliberately different observations from the source and keep currency scale exact.
    price = 100 if bound[0].cents != 100 else 200
    rewritten = re.sub(MONEY, "#price#", prompt)
    rewritten = re.sub(r"\b[0-9]+\b", str(count), rewritten).replace("#price#", f"${price // 100}.00")
    contrast = pattern.sub(
        lambda m: "shipping containers" if m.group().lower().endswith("s") else "shipping container",
        rewritten,
    )
    return bound[1], rewritten, contrast, price


def _exam(questions, source):
    system = (
        "Independently classify each entire purchase request using the supplied shop definition. "
        "Some prices apply to one individual end item and some apply to an entire container. "
        "For each request whose requested result is the simple subtotal with one unambiguous PER-ITEM price, "
        "return that subtotal in integer cents. If the price is per container or unspecified, the requested "
        "output differs, or there is a condition/extra charge, return -1. Judge each row independently."
    )
    return _messages(
        system, dict(shop=source, queries={f"answer{i}": q for i, q in enumerate(questions)})
    ), _schema({f"answer{i}": NUMBER for i in range(len(questions))})


def _read(file):
    return json.loads(file.read_bytes())


def _run(store, job, request, guard, replay=False):
    identity = request["teacher"]
    src, nouns = _source(store, request["graph_id"])
    aliases = src["aliases"]
    if src["source_id"] != request["source_id"]:
        raise ValueError("Source changed since wording acquisition")
    learned = store.path / "example-induction-v1" / "jobs" / src["lesson_id"] / "request.json"
    lesson = _read(learned)["lesson"]
    receipts, accepted, declined = [], [], []

    def observation(name, specification):
        if replay and not all((job / (name + s)).is_file() for s in ("-query.json", ".json")):
            raise ValueError("Missing saved observation; a replay may never call a teacher")
        obs = _observe(job, name, *specification, identity, guard)
        if any(c["id"] == obs["id"] for c in receipts):
            raise ValueError("Repeated teacher observation")
        receipts.append({k: obs[k] for k in ("id", "usage", "elapsed_ms")})
        return obs["structured"]

    source_prompts = list(request["prompts"])
    for i, seed in enumerate(request["prompts"]):
        anchor = signature(seed, aliases)
        if not anchor:
            raise ValueError("Missing or ambiguous anchor slots in teaching prompt")
        if request.get("curriculum") == "scaffold":
            if i == 0:
                source_prompts.extend(_scaffold_queries(observation, seed, aliases))
        elif request.get("curriculum") == "roles":
            if i == 0:
                source_prompts.extend(_role_examples(observation, anchor[0].alias))
        else:
            generated = observation(f"variants-{i}", _generation(seed, anchor[0].alias))
            source_prompts.extend(generated[f"q{j}"] for j in range(GEN_COUNT))
    ready = []
    for i, prompt in enumerate(dict.fromkeys(source_prompts)):
        count = (2, 3, 4)[i % 3]
        proposal = _variant(prompt, aliases, nouns, count)
        if proposal:
            sig, changed, negative, price = proposal
            ready.append(
                dict(
                    prompt=prompt,
                    shape=sig,
                    positive=changed,
                    negative=negative,
                    expected=price * evaluate(src["program"], count),
                )
            )
        else:
            declined.append(
                dict(prompt=prompt, reason="Missing literal source-grounded roles or unsupported scope")
            )
    for start in range(0, len(ready), CHUNK):
        rows = ready[start : start + CHUNK]
        # Interleave the sides in a reproducible order without exposing which answers are expected.
        cases = sorted(
            ((r[k], i, k) for i, r in enumerate(rows) for k in ("positive", "negative")),
            key=lambda case: _digest(case[0]),
        )
        result = observation(f"audit-{start}", _exam([r[0] for r in cases], lesson))
        labels = {(i, k): result[f"answer{slot}"] for slot, (_, i, k) in enumerate(cases)}
        for i, row in enumerate(rows):
            verdict = dict(
                changed_answer=labels[i, "positive"],
                changed_basis=labels[i, "negative"],
                expected=row["expected"],
                prompt=row["prompt"],
            )
            if verdict["changed_answer"] == row["expected"] and verdict["changed_basis"] == -1:
                accepted.append({**verdict, "shape": row["shape"]})
            else:
                declined.append({**verdict, "reason": "Independent price-basis or numerical test failed"})
    if not accepted:
        return dict(status="withheld", accepted=[], declined=declined, calls=receipts)
    patterns = build_patterns([r["shape"] for r in accepted])
    # Reject any candidate which itself generalizes onto one of the teacher's negative contrast items.
    if any(matches(signature(row["negative"], aliases)[1], patterns) for row in ready):
        return dict(
            status="withheld",
            reason="Candidate accepts a changed price basis",
            declined=declined,
            calls=receipts,
        )
    return dict(
        status="qualified",
        graph_id=src["id"],
        source_id=src["source_id"],
        patterns=patterns,
        accepted=accepted,
        declined=declined,
        calls=receipts,
    )


def _install(store, request, result):
    if result["status"] != "qualified":
        return
    root = store.path / FOLDER
    with _lock(root / "publish.lock"):
        current = root / "active.json"
        records = {}
        if current.is_file():
            old = _read(current)
            if old["version"] != VERSION or old["sha256"] != _digest(old["records"]):
                raise ValueError("Existing wording artifact is inconsistent")
            records = old["records"]
        key = result["graph_id"]
        evidence = _digest([request, result])
        record = records.get(key)
        if record and record["source_id"] != result["source_id"]:
            raise ValueError("Previous wording belongs to an older graph")
        patterns = result["patterns"]
        ids = set()
        if record:
            ids = set(record["evidence"])
            if evidence in ids:
                return
            earlier = record["patterns"]
            patterns = dict(
                full=sorted(set(earlier["full"]) | set(patterns["full"])),
                parts={
                    r: sorted(set(earlier["parts"][r]) | set(items)) for r, items in patterns["parts"].items()
                },
            )
        records[key] = dict(
            source_id=result["source_id"], evidence=sorted(ids | {evidence}), patterns=patterns
        )
        _save(current, dict(version=VERSION, records=records, sha256=_digest(records)))


def teach(store, lesson_id, graph_id, prompts, curriculum="paraphrases"):
    if (
        not isinstance(lesson_id, str)
        or not IDENTIFIER.fullmatch(lesson_id)
        or not isinstance(graph_id, str)
        or not re.fullmatch("[a-f0-9]{64}", graph_id)
        or not isinstance(prompts, list)
        or curriculum not in ("paraphrases", "roles", "scaffold")
        or not 1 <= len(prompts) <= 3
        or any(not isinstance(p, str) or not 1 <= len(p) <= 512 for p in prompts)
    ):
        raise ValueError("Invalid purchase wording lesson")
    store = store if isinstance(store, RamAdmissions) else ram_admission_store(store)
    src, _ = _source(store, graph_id)
    request = dict(
        version=VERSION,
        lesson_id=lesson_id,
        graph_id=graph_id,
        source_id=src["source_id"],
        prompts=prompts,
        teacher=teacher_configuration(),
    )
    if curriculum != "paraphrases":
        request["curriculum"] = curriculum
    job = store.path / FOLDER / "jobs" / lesson_id
    with _lock(job / "learn.lock"), guarded_training() as guard:
        path = job / "request.json"
        if path.exists() and _read(path) != request:
            raise ValueError("Wording lesson ID already assigned")
        if not path.exists():
            _save(path, request)
        result = _run(store, job, request, guard, replay=(job / "result.json").is_file())
        _save(job / "result.json", result)
        guard.check()
        _install(store, request, result)
        return result


def replay(store, evidence, lesson_id):
    """Locally replay raw acquired observations against the destination's original graph."""
    if not IDENTIFIER.fullmatch(lesson_id):
        raise ValueError("Invalid wording lesson name")
    store = store if isinstance(store, RamAdmissions) else ram_admission_store(store)
    job = Path(evidence) / "jobs" / lesson_id
    request = _read(job / "request.json")
    if request["version"] != VERSION or request["lesson_id"] != lesson_id:
        raise ValueError("Wording evidence IDs disagree")
    dest = store.path / FOLDER / "jobs" / lesson_id
    with _lock(dest / "learn.lock"), guarded_training() as guard:
        result = _run(store, job, request, guard, replay=True)
        if json.loads(encode(result)) != _read(job / "result.json") or result["status"] != "qualified":
            raise ValueError("Wording evidence did not reproduce admission")
        for f in sorted(job.glob("*.json")):
            copy = dest / f.name
            if copy.exists() and copy.read_bytes() != f.read_bytes():
                raise ValueError("Conflicting wording evidence")
        for f in sorted(job.glob("*.json")):
            if not (dest / f.name).exists():
                _save(dest / f.name, _read(f))
        guard.check()
        _install(store, request, result)
    return result
