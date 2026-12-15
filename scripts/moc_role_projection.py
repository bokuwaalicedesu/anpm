"""Read generic binary relations from two actors in one complete assertion.

Event direction and requested role come from verified records. The executable
truth table maps those two quantities to a literal character span.
"""

from base64 import b85decode, b85encode
from functools import lru_cache
import json
import re
import zlib

from moc_context_links import contract_id
from moc_ram import encode

VERSION = "actor-projection.v1"
LIMIT = 128
# Closed-class grammar and negative evidence only. Words identifying a
# topic, role, affirmative action or object are supplied by the teacher.
BLOCK = set(
    """and or no not neither nor if unless else but except without cannot perhaps maybe may might
could would should possibly probably apparently presumably seems seemed almost nearly instead falsely
never nobody nothing noone anyone anybody anything someone somebody something everyone everybody
everything whoever whatever each unspecified unknown unidentified named unnamed both one ones
none either other others all only hypothetical supposedly before after until whether why
conditionally optionally approximate approximately unlikely likely possibly undetermined uncertain""".split()
)
PRONOUN = set(
    """i me my mine we us our ours you your yours he him his she her hers it its they them their
theirs themselves yourself ourselves myself himself herself itself anyone person people somebody name
someone somebody unknown unnamed anonymous redacted man woman child parent self friend player actor
participant student contestant individual first second same two three four few many some that this these
those false true yes any all ever nobody noone neither nothing neither somebody who whom whose how
what when where which any another here there such more less most zero several can must shall
whomever whosoever yourselves unclear ambiguous opponent other unknown anybody mystery witness is has have had was were will be been being does do did did please suppose assume supposed""".split()
)
PREFIX = {
    "a",
    "an",
    "the",
    "at",
    "from",
    "in",
    "to",
    "during",
    "with",
    "as",
    "for",
    "on",
    "by",
    "of",
}
WORDS = re.compile(r"[A-Za-z]+")
_NAME = re.compile(r"[A-Z][a-z]{1,21}\Z")


def normalized(s):
    return " ".join(s.casefold().split())


def parse(prompt):
    if not isinstance(prompt, str) or len(prompt) > 290 or prompt.count("?") != 1:
        return None
    i = prompt.index("?")
    q = prompt[:i].strip()
    body = prompt[i + 1 :].strip()
    if not re.fullmatch(r"[A-Za-z]+(?:[ ]+[A-Za-z]+){0,13}", q) or not re.fullmatch(
        r"[A-Za-z]+(?:(?:,? +)[A-Za-z]+){2,19}\.?", body
    ):
        return None
    if len(body) > 175 or (BLOCK & {w.lower() for w in WORDS.findall(q + " " + body)}):
        return None
    body = body.removesuffix(".")
    caps = []
    for m in WORDS.finditer(body):
        word = m.group()
        if word.islower():
            continue
        if m.start() == 0 and word.lower() in PREFIX and word == word.capitalize():
            continue
        if not _NAME.fullmatch(word) or word.lower() in PRONOUN | PREFIX:
            return None
        caps.append(m)
    if len(caps) != 2 or caps[0].group() == caps[1].group():
        return None
    names = [m.group() for m in caps]
    for name in names:
        if len(re.findall(rf"\b{name}\b", prompt, re.I)) != 1:
            return None
    start = prompt.index(body, i + 1)
    spans = [[start + m.start(), start + m.end()] for m in caps]
    x, y = caps
    event = (
        body[: x.start()] + "@0" + body[x.end() : y.start()] + "@1" + body[y.end() :]
    )
    return dict(
        question=normalized(q), event=normalized(event), actors=names, spans=spans
    )


def reader_key(slot):
    return dict(
        domain="text_relation", policy=VERSION, operation="read_event", part=slot
    )


def graph_key(table):
    return dict(
        domain="text_relation", policy=VERSION, operation="select_actor", table=table
    )


def pack(table):
    return [VERSION, b85encode(zlib.compress(encode(table), 9)).decode()]


def unpack(program):
    if len(program) != 2 or program[0] != VERSION or len(program[1]) > 65536:
        raise ValueError("Unrecognized text relation.")
    stream = zlib.decompressobj()
    x = json.loads(stream.decompress(b85decode(program[1]), 131072))
    if not stream.eof or stream.unused_data:
        raise ValueError("Corrupt text relation.")
    if (
        type(x) is not dict
        or type(x.get("table")) is not int
        or x["table"] not in (6, 9)
        or not isinstance(x.get("topic"), str)
        or not 1 <= len(x["topic"]) <= 48
        or not isinstance(x.get("anchors"), list)
        or len(x["anchors"]) != 2
    ):
        raise ValueError("Incomplete binary relation.")
    if "parent" in x and (type(x["parent"]) is not int or not 0 <= x["parent"] < LIMIT):
        raise ValueError("Invalid parent reader.")
    for tag in ("q", "e"):
        subset = tag == "e" and "parent" in x
        veto = x.get("veto_" + tag, [])
        if not isinstance(veto, list) or any(not isinstance(y, str) for y in veto):
            raise ValueError("Invalid veto list.")
        table = x.get(tag)
        if (
            type(table) is not dict
            or not 1 <= len(table) <= 512
            or set(table) & set(veto)
            or any(type(v) is not int or v not in (0, 1) for v in table.values())
            or (not subset and set(table.values()) != {0, 1})
        ):
            raise ValueError("Missing roles or event direction.")
        if any(len(k) > 180 or not k or type(v) is not int for k, v in table.items()):
            raise ValueError("Invalid relation labels.")
    if any(type(a) is not str for a in x["anchors"]):
        raise ValueError("Invalid anchor.")
    hints = x.get("transform", [])
    if (
        type(hints) is not list
        or len(hints) > 512
        or any(
            type(pair) is not list
            or len(pair) != 3
            or pair[0] not in ("word", "prefix")
            or any(
                not isinstance(u, str) or not re.fullmatch(r"[a-z]+( [a-z]+)?", u)
                for u in pair[1:]
            )
            for pair in hints
        )
    ):
        raise ValueError("Invalid substitutions.")
    if [x["q"].get(q) for q in x["anchors"]] != [0, 1]:
        raise ValueError("Inconsistent anchors.")
    checked = x.get("isolated", {})
    if not isinstance(checked, dict) or (checked and "parent" in x) or len(checked) > 4:
        raise ValueError("Invalid single-question evidence.")
    for phrase, entry in checked.items():
        if (
            phrase not in x.get("veto_e", [])
            or not isinstance(entry, dict)
            or not isinstance(entry.get("equivalent"), str)
            or entry["equivalent"] not in x["e"]
            or not isinstance(entry.get("extra"), dict)
            or len(entry["extra"]) > 2
            or any(
                k in x["q"]
                or k in x.get("veto_q", ())
                or type(i) is not int
                or i not in (0, 1)
                for k, i in entry["extra"].items()
            )
        ):
            raise ValueError("Inconsistent single-question evidence.")
    return x


def emit(event, pair):
    return event.replace("@0", pair[0]).replace("@1", pair[1]).strip() + "."


@lru_cache(maxsize=16)
def _loaded(program):
    return unpack(program)


@lru_cache(maxsize=LIMIT)
def _signature(program):
    from hashlib import sha256

    return sha256(program[1].encode()).hexdigest()


def readers(store):
    bases = {}
    verified = set()
    for n in range(LIMIT):
        r = store.lookup_execution(reader_key(n))
        if not r:
            break
        data = _loaded(tuple(r["program"]))
        table = data["table"]
        if "parent" in data:
            original = bases.get(data["parent"])
            if (
                not original
                or data.get("fingerprint") != original[0]
                or table != original[1]
                or data["anchors"] != original[2]
            ):
                raise ValueError("Missing or changed binary reader.")
        else:
            bases[n] = (_signature(tuple(r["program"])), table, data["anchors"])
        if table not in verified:
            graph = store.lookup_execution(graph_key(table))
            if not graph or graph["program"] != [VERSION, f"{table:02x}"]:
                raise ValueError("Missing or mismatched binary selector.")
            verified.add(table)
        yield n, data


def choose(table, question, event):
    return (table >> (question * 2 + event)) & 1


@lru_cache(maxsize=LIMIT)
def _bigrams(words):
    return {pair for e in words for pair in zip(e.split(), e.split()[1:])}


def read_field(model, field, text):
    if text in model.get("veto_" + field, ()):
        return None
    lex = model[field]
    if text in lex:
        return lex[text], text
    candidates = {}
    for kind, a, b in model.get("transform", ()):
        for u, v in ((a, b), (b, a)):
            if kind == "prefix" and field == "q" and text.startswith(u + " "):
                alias = v + text[len(u) :]
            elif kind == "word" and field == "e":
                words = text.split()
                if words.count(u) != 1:
                    continue
                i = words.index(u)
                if not i or (words[i - 1], u) not in _bigrams(tuple(lex)):
                    continue
                words[i] = v
                alias = " ".join(words)
            else:
                continue
            if alias in lex:
                candidates[alias] = lex[alias]
    if len(set(candidates.values())) != 1:
        return None
    word = min(candidates)
    return candidates[word], word


def isolated_fields(bank, model, q, e):
    """Inherit only a verified same-position substitution. Preserve the
    entire modifier and the child's question scope. No generic wildcard."""
    for text, entry in bank.items():
        if e != text and not e.startswith(text + " in "):
            continue
        if e != text and e in model.get("veto_e", ()):
            continue
        changed = entry["equivalent"] + e[len(text) :]
        if changed not in model["e"]:
            continue
        query = read_field(model, "q", q)
        if not query and e == text and "parent" not in model and q in entry["extra"]:
            query = (entry["extra"][q], q)
        if query:
            return query, (model["e"][changed], changed)
    return None, None


def infer(prompt, store):
    if (isinstance(prompt, str) and hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_relations import lib as _rel_lib, take_json
        out = _C.c_void_p()
        rc = _rel_lib().anpm_role_projection_serve(
            str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out)
        )
        if rc == 0:
            return None
        if rc == 1:
            link = take_json(out)["bindings"]
            if "spans" in link:
                link["spans"] = [tuple(s) for s in link["spans"]]
            if "span" in link and isinstance(link["span"], list):
                link["span"] = tuple(link["span"])
            return link
    fields = parse(prompt)
    if not fields:
        return None
    q, e = fields["question"], fields["event"]
    found = None
    families = {}
    try:
        for slot, m in readers(store):
            group = m.get("parent", slot)
            if group == slot:
                families[group] = m.get("isolated", {})
            rq, revent = read_field(m, "q", q), read_field(m, "e", e)
            recovered = False
            if not (rq and revent):
                rq, revent = isolated_fields(families[group], m, q, e)
                recovered = bool(revent)
            if not (rq and revent):
                continue
            terms = {
                t
                for text in list(m["q"]) + list(m["e"]) + [m["topic"]]
                for t in text.lower().split()
            }
            if any(n.lower() in terms for n in fields["actors"]):
                continue
            bq, be = rq[0], revent[0]
            group = m.get("parent", slot)
            if found is not None:
                if (group, bq, be) != (
                    found["parent"],
                    found["question_bit"],
                    found["event_bit"],
                ):
                    return None
                continue
            index = choose(m["table"], bq, be)
            span = fields["spans"][index]
            found = dict(
                **fields,
                topic=m["topic"],
                question_bit=bq,
                event_bit=be,
                index=index,
                matched_question=rq[1],
                matched_event=revent[1],
                span=span,
                table=m["table"],
                slot=slot,
                parent=group,
                isolated_review=recovered,
                answer=prompt[slice(*span)],
                graph_contract_id=contract_id(graph_key(m["table"])),
                reader_contract_id=contract_id(reader_key(slot)),
            )
    except (TypeError, KeyError, ValueError, zlib.error):
        return None
    return found


def handle(prompt, store, run, stage, admission):
    link = infer(prompt, store)
    if not link:
        return False
    contract = reader_key(link["slot"])
    admission(
        "hit",
        "Identify the requested role and the order of the two people",
        "ok",
        contract=contract,
        receipt_contract_id=link["reader_contract_id"],
    )
    stage(
        "role_projection",
        "Choose the person and copy the name from the source sentence",
        "ok",
        link,
    )
    run.update(
        route="moc",
        accepted=True,
        variant="actor_projection",
        answer=link["answer"],
        bindings=link,
        contract_id=link["reader_contract_id"],
        program=[VERSION, f"{link['table']:02x}"],
        prompt_rows=0,
        decode_rows=0,
        reason="A verified text relationship selected this exact source span.",
    )
    return True
