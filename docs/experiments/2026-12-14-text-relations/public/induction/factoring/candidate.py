"""Offline clause composition experiment. Inputs are verified relations, never test prompts."""

from pathlib import Path
import json
import re

from moc_context_links import contract_id
from moc_count_lesson import unit_forms
from moc_three_port_calculus import parse, graph, VERSION, evaluate
from moc_rate_alias import shape


STUDY = Path(__file__).resolve().parents[1]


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


def grounded(store, q, source):
    frame = pieces(q)
    if not frame:
        raise ValueError("Untyped source")
    data = (store.lookup_execution(frame["key"]) or {}).get("program") or []
    if len(data) != 6 or data[0] != VERSION:
        raise ValueError("Missing signed program.")
    _, code, unit, *names = data
    return dict(
        source=source,
        code=code,
        unit=unit,
        names=names,
        claim=frame["claim"],
        goal=frame["goal"],
        basis=frame["basis"],
        duration=frame["duration"],
        key=frame["key"],
    )


def sources(store):
    pairs = []
    others = []
    # The proof folders, prompt records and execution bindings establish
    # what was learned. The independent evaluator's files are absent.
    for proof in sorted(STUDY.glob("*/evidence/*/*/lesson.json")):
        lst = read(proof)["frames"]
        pair = [
            dict(
                grounded(store, r["prompt"], proof.parents[3].name + str(i)),
                cue=r["condition"],
            )
            for i, r in enumerate(lst)
        ]
        pairs.append(pair)
    for proof in sorted((STUDY / "coaching").glob("*/evidence/*/*/alias-proof.json")):
        q = read(proof.parent / "amount.json")["prompt"]
        others.append(grounded(store, q, proof.parents[3].name))
    return pairs, others


def polarity(claim, cues):
    found = []
    for phrase, code in cues.items():
        # The optional definite article is adjacent to the particular
        # signed condition. All remaining words are preserved.
        for m in re.finditer(r"\b(?:the )?" + re.escape(phrase) + r"\b", claim):
            found.append((claim[: m.start()] + "{relation}" + claim[m.end() :], code))
    if not found:
        return claim, None
    if len(found) == 1:
        return found[0]
    return None, None


def build(store):
    pairs, examples = sources(store)
    groups = []
    for first, second in pairs:
        if first["code"] == second["code"] or first["goal"] != second["goal"]:
            continue
        cues = {row["cue"]: row["code"] for row in (first, second)}
        left, code = polarity(first["claim"], cues)
        right, other = polarity(second["claim"], cues)
        if not left or left != right or code == other:
            continue
        included = [first, second]
        dims = {first["unit"]}
        # Another physical unit needs an actual shared-goal witness here.
        for row in examples:
            if row["duration"] == first["duration"] and row["goal"] == first["goal"]:
                dims.add(row["unit"])
        for row in examples:
            template, sign = polarity(row["claim"], cues)
            if (
                row["unit"] not in dims
                or row["duration"] != first["duration"]
                or not template
                or (sign and sign != row["code"])
                or (not sign and row["goal"] != first["goal"])
            ):
                continue
            if any(
                word in row["goal"].lower().split()
                for unit in dims
                for word in unit_forms(unit)
            ):
                continue
            included.append(row)
        groups.append(dict(cues=cues, rows=included))
    return groups


def matching(groups, question):
    frame = pieces(question)
    if not frame:
        return [], dict(reason="shape")
    grounded = {"claim": False, "goal": False, "basis": False}
    matches = []
    for group in groups:
        template, code = polarity(frame["claim"], group["cues"])
        if not template:
            continue
        claims = []
        goals = []
        units = []
        for row in group["rows"]:
            if row["duration"] != frame["duration"]:
                continue
            if polarity(row["claim"], group["cues"])[0] == template:
                claims.append(row)
            if row["goal"] == frame["goal"]:
                goals.append(row)
            if row["basis"] == frame["basis"]:
                units.append(row)
        grounded["claim"] |= bool(claims)
        grounded["goal"] |= bool(goals)
        grounded["basis"] |= bool(units)
        if not claims or not goals or not units:
            continue
        for claim in claims:
            for measured in units:
                matches.append(
                    dict(
                        code=code or claim["code"],
                        unit=measured["unit"],
                        names=claim["names"],
                        grounding=[
                            claim["source"],
                            goals[0]["source"],
                            measured["source"],
                        ],
                    )
                )
    return matches, grounded


def probe(groups, store, question):
    matches, check = matching(groups, question)
    outcomes = {(x["code"], x["unit"], tuple(x["names"])) for x in matches}
    if len(outcomes) != 1:
        return
    code, unit, names = outcomes.pop()
    key = graph(bytes.fromhex(code))
    target = (store.lookup_execution(key) or {}).get("program") or ()
    if list(target) != [VERSION, code]:
        return
    cols = pieces(question)["ports"]
    y = evaluate(bytes.fromhex(code), cols)
    suffix = unit_forms(unit)[int(abs(y) != 1)]
    roles = {tag: dict(label=name, **p) for tag, p, name in zip("abc", cols, names)}
    return dict(
        answer=f"{y} {suffix}",
        output=y,
        roles=roles,
        unit=suffix,
        postfix=code,
        graph_contract_id=contract_id(key),
        grounds=dict(zip(("claim", "goal", "rate_units"), matches[0]["grounding"])),
    )
