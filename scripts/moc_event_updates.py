"""Add verified surface forms to a published placing reader using durable, typed links."""

from base64 import b85decode, b85encode
from functools import lru_cache
import json
import zlib

from moc_context_links import contract_id, matching_targets, remember, resolve
from moc_event_scope import (
    SELECTOR,
    _bind_question,
    _reader,
    _validate,
    key,
    select_key,
)
from moc_ram import encode
from moc_router_cycle import _lock

VERSION = "event-language.v1"
ROLE, INPUT, OUTPUT = "bind_language", "surface_forms", "rank_scope"
BANKS = ("q", "pred", "scopes", "question_forms", "placing_forms", "frame_forms")


def _normalize(delta):
    if not isinstance(delta, dict) or delta.keys() - {*BANKS, "joins"}:
        raise ValueError("Unexpected event language field.")
    if any(not isinstance(delta.get(bank, {}), dict) for bank in BANKS):
        raise ValueError("Expected a mapping from source words to meanings.")
    joins = delta.get("joins", [])
    if not isinstance(joins, list) or any(not isinstance(x, str) for x in joins):
        raise ValueError("Invalid question modifiers.")
    return {
        **{b: dict(delta[b]) for b in BANKS if delta.get(b)},
        **({"joins": sorted(set(joins))} if joins else {}),
    }


def merge_model(model, delta):
    """Preserve existing readings, including implicit stem + stage expressions."""
    delta = _normalize(delta)
    out = dict(model)
    for bank in BANKS:
        additions = delta.get(bank, {})
        if any(
            k in model.get(bank, {}) and encode(model[bank][k]) != encode(v)
            for k, v in additions.items()
        ):
            raise ValueError("A learned expression already has a different meaning.")
        if bank in model or additions:
            out[bank] = {**model.get(bank, {}), **additions}
    out["joins"] = sorted(set(model.get("joins", [])) | set(delta.get("joins", [])))
    _validate(out)
    if any(out.get(b) for b in BANKS[3:]):
        from moc_event_report import evaluate_report
        evaluate_report("", out)  # Native schema and meaning validation before publication.
    for question in out["q"]:
        if _bind_question(question, out) is None:
            raise ValueError("Conflicting interpretations of the requested placing.")
    # Also prevent ambiguity between two verified stems with overlapping suffixes.
    parses = {}
    for stem in out["joins"]:
        rank = out["q"][stem][0]
        for cue, scope in out["scopes"].items():
            phrase = stem + " " + cue
            meaning = (rank, scope)
            if parses.setdefault(phrase, meaning) != meaning:
                raise ValueError("Ambiguous stage attachment.")
    # A full predicate and a predicate with an attached scope must not compete.
    forms = set()
    for predicate in out["pred"]:
        for cue in out["scopes"]:
            phrase = predicate + " " + cue
            if phrase in out["pred"] or phrase in forms:
                raise ValueError("Ambiguous position and stage boundaries.")
            forms.add(phrase)
    return out


def _pack_delta(delta):
    return (VERSION, b85encode(zlib.compress(encode(delta), 9)).decode("ascii"))


@lru_cache(maxsize=64)
def _decode(program):
    if (
        len(program) != 2
        or program[0] != VERSION
        or not isinstance(program[1], str)
        or len(program[1]) > 32768
    ):
        raise ValueError("Invalid language extension.")
    stream = zlib.decompressobj()
    blob = stream.decompress(b85decode(program[1]), 65536)
    if not stream.eof or stream.unused_data:
        raise ValueError("Truncated or oversized language extension.")
    return _normalize(json.loads(blob))


def unpack_delta(program):
    return _decode(tuple(program))


@lru_cache(maxsize=128)
def _identity(base, program):
    return dict(
        domain="event_scope",
        operation="extend_language",
        policy=VERSION,
        base=contract_id(base),
        data=contract_id(program),
    )


def _programs(store, base):
    found = []
    for digest in sorted(matching_targets(store.path, key(), ROLE, INPUT, OUTPUT)):
        record = store.lookup_execution_id(digest)
        if not record:
            raise ValueError("Linked race language checkpoint is missing.")
        program = tuple(record["program"])
        identity = _identity(base, program)
        if contract_id(identity) != digest or not resolve(
            store.path, key(), ROLE, identity, INPUT, OUTPUT
        ):
            raise ValueError("Invalid race language dependency.")
        found.append((digest, program))
    return tuple(found)


@lru_cache(maxsize=16)
def _combined(base, programs):
    model = _reader(base)
    if not programs:
        return model
    # Links have content addresses. An attachment can target a stem learned
    # in another lesson, so validate the union independently of digest order.
    union = {bank: {} for bank in BANKS}
    joins = set()
    for _, program in programs:
        delta = _decode(program)
        for bank in BANKS:
            for phrase, value in delta.get(bank, {}).items():
                if phrase in union[bank] and encode(union[bank][phrase]) != encode(
                    value
                ):
                    raise ValueError("Linked lessons disagree.")
                union[bank][phrase] = value
        joins.update(delta.get("joins", []))
    union["joins"] = sorted(joins)
    return merge_model(model, union)


def load_model(store):
    base = store.lookup_execution(key())
    selector = store.lookup_execution(select_key())
    if not base or not selector or tuple(selector["program"]) != SELECTOR:
        return None
    base = tuple(base["program"])
    return _combined(base, _programs(store, base))


def admit_delta(store, delta, evidence):
    """Write the checkpoint first. Publishing its edge makes it visible to live readers."""
    delta = _normalize(delta)
    if not delta or not evidence.get("teacher_request_id") or not evidence.get("proof"):
        raise ValueError("A language extension requires verified teacher evidence.")
    with _lock(store.path / VERSION / "publication.lock"):
        base = store.lookup_execution(key())
        selector = store.lookup_execution(select_key())
        if not base or not selector or tuple(selector["program"]) != SELECTOR:
            raise ValueError("The base race reader and selector must be available.")
        base = tuple(base["program"])
        programs = _programs(store, base)
        model = _combined(base, programs)
        merge_model(model, delta)
        # Keep just the novel expressions. A retry of the same complete proposal
        # may arrive after another worker has already published the evidence.
        additions = {
            bank: {k: v for k, v in delta.get(bank, {}).items() if k not in model.get(bank, {})}
            for bank in BANKS
        }
        additions["joins"] = sorted(set(delta.get("joins", [])) - set(model["joins"]))
        novel = _normalize(additions)
        if not novel:
            for digest, program in programs:
                if _decode(program) == delta:
                    return digest
            raise ValueError("These language bindings are already present.")
        program = _pack_delta(novel)
        identity = _identity(base, program)
        store.admit(identity, list(program), evidence)
        store.flush(identity)
        remember(store.path, key(), ROLE, identity, INPUT, OUTPUT)
        return contract_id(identity)


def try_extensions(prompt, store, base):
    from moc_event_scope import evaluate

    programs = _programs(store, base)
    if not programs:
        return None
    model = _combined(base, programs)
    result = evaluate(prompt, model)
    if not result:
        return None
    question = result["question"]
    matches = {bank: set(words) for bank, words in result.get("language_forms", {}).items()}
    for bank in (*BANKS, "joins"):
        matches.setdefault(bank, set())
    matches["q"].add(question)
    for stem in model["joins"]:
        if (
            question.startswith(stem + " ")
            and question[len(stem) + 1 :] in model["scopes"]
        ):
            matches["q"].add(stem)
            matches["joins"].add(stem)
            matches["scopes"].add(question[len(stem) + 1 :])
    for fact in result["facts"]:
        words = fact["predicate"]
        matches["pred"].add(words)
        for marker in fact["markers"]:
            cue = marker["phrase"]
            matches["scopes"].add(cue)
            # A bare section heading can depend on two verified preposition forms.
            if cue not in model["scopes"]:
                for phrase in model["scopes"]:
                    pre, _, rest = phrase.partition(" ")
                    if pre in ("in", "during") and rest.removeprefix(
                        "the "
                    ) == cue.removeprefix("the "):
                        matches["scopes"].add(phrase)
            if words.endswith(" " + cue):
                matches["pred"].add(words[: -(len(cue) + 1)])
    result["active_language_extensions"] = [digest for digest, _ in programs]
    used = {}
    for digest, program in programs:
        touched = {
            bank: sorted(words)
            for bank, entries in _decode(program).items()
            if (words := matches[bank].intersection(entries))
        }
        if touched:
            used[digest] = touched
    result["used_language_extensions"] = list(used)
    result["used_language_forms"] = used
    return result
