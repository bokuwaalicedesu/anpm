"""Induce a compact two-operand integer graph from finished, changed-input teacher observations."""

import hashlib
import operator
import re
from dataclasses import dataclass
from time import perf_counter

from moc_teacher_graph import execute, pack

WORD = r"[a-z]+"
NUMBER = r"0|[1-9][0-9]{0,8}"
FLAGS = re.IGNORECASE | re.ASCII
# A transfer has an explicit outside source and keeps the speaker as the receiver.
PERSON = (r"(?:another person|someone(?: else)?|somebody(?: else)?|"
          r"(?:a|my) (?:friend|neighbou?r|parent|sibling|colleague)|(?-i:[A-Z][a-z]{1,39}))")
RECEIPT_VERBS = {"get": "get", "got": "get", "receive": "receive", "received": "receive"}
NON_DONORS = {"me", "mine", "myself", "self", "my", "nobody", "noone", "none", "nowhere",
              "them", "themself", "themselves", "us", "you", "him", "her", "it", "i"}
TRANSFER_FRAME = "single-owner-external-receipt-v1"
STORY = re.compile(
    rf"(?:if\s+)?i\s+(?:have|had|start(?:ed)? with)\s+(?P<base>{NUMBER})\s+(?P<unit>{WORD})"
    # Omitting the second "I" requires an explicit conjunction or "then".
    rf"(?:[\s,;.]+(?:and\s+)?(?:then\s+)?i\s+|[\s,;.]+(?:and(?:\s+then)?|then)\s+)"
    rf"(?P<action>{WORD}(?:\s+away)?)\s+(?P<delta>{NUMBER})"
    rf"(?:\s+(?:(?P<extra>more)\s+)?(?P<second>of them|of those|more|{WORD}))?"
    rf"(?:\s+from\s+(?P<source>{PERSON}))?[\s,;.]+"
    rf"how many(?:\s+(?P<asked>(?!(?:do|i|are|remain)\b){WORD}))?\s+"
    rf"(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?: left| now| in total| altogether)?|are left|remain|are remaining)\s*[?.!]*",
    FLAGS,
)
EXPRESSION = re.compile(
    rf"(?:what\s+is\s+)?(?P<base>{NUMBER})(?:\s+(?P<unit>{WORD}))?\s*"
    rf"(?P<action>[+−-]|\bminus\b|\bplus\b)\s*(?P<delta>{NUMBER})(?:\s+(?P<second>{WORD}))?\s*[?.!]*",
    FLAGS,
)
OPS = {"add": operator.add, "subtract": operator.sub}
OP_WORD = {"plus": "add", "+": "add", "minus": "subtract", "-": "subtract", "−": "subtract"}
PROBES = ((31, 7), (48, 11), (73, 4))


# English count agreement only; do not infer arithmetic from a noun or verb.
# Keep uninflected nouns unchanged and decline ambiguous singular rewrites.
INVARIANT = {"fish", "sheep", "deer", "species", "series", "aircraft", "means", "news",
             "kg", "g", "mg", "km", "m", "cm", "mm", "l", "ml", "hz", "khz", "mhz"}
IRREGULAR = {"people": "person", "children": "child", "teeth": "tooth", "feet": "foot",
             "mice": "mouse", "geese": "goose", "men": "man", "women": "woman"}


def unit_forms(word):
    """Return (singular, plural) for a small English count-noun inflection grammar."""
    if not word or word in INVARIANT:
        return word, word
    for plural, singular in IRREGULAR.items():
        if word in (plural, singular):
            return singular, plural
    if word.endswith("ies") and len(word) > 3:
        # -ie and consonant-y plurals overlap. Common -ie nouns keep their e.
        singular = word[:-1] if word in {"cookies", "pies", "ties", "brownies", "movies"} else word[:-3]+"y"
        return singular, word
    if word.endswith(("ches", "shes", "sses", "xes", "zzes")) or word in {"buses", "statuses"}:
        return word[:-2], word
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1], word
    if len(word) > 1 and word.endswith("y") and word[-2] not in "aeiou":
        return word, word[:-1]+"ies"
    if word.endswith(("ch", "sh", "s", "x", "z")):
        return word, word+"es"
    return word, word+"s"


@dataclass
class CountFrame:
    match: re.Match
    context: dict
    unit: str
    explicit: str = ""

    @property
    def inputs(self):
        return int(self.match["base"]), int(self.match["delta"])

    def changed_prompt(self, base, delta):
        text = self.match.string
        edits = [(self.match.span("base"), str(base)), (self.match.span("delta"), str(delta))]
        if self.context.get("frame") == TRANSFER_FRAME:
            for slot, count in (("unit", base), ("second", delta)):
                original = self.match[slot]
                if original and original.lower() in unit_forms(self.unit):
                    edits.append((self.match.span(slot), unit_forms(self.unit)[count != 1]))
        for (start, end), value in sorted(edits, reverse=True):
            text = text[:start] + value + text[end:]
        return text

    def format_answer(self, value):
        singular, plural = unit_forms(self.unit)
        unit = singular if abs(value) == 1 else plural
        quantity = f"{value} {unit}" if unit else str(value)
        if self.context.get("frame") == TRANSFER_FRAME:
            return quantity + " now."
        return quantity + ("." if self.explicit else " left.")


def bind(prompt):
    if not isinstance(prompt, str):
        return None
    match = STORY.fullmatch(prompt.strip())
    if match:
        action, unit, second, asked = (str(match[k] or "").lower() for k in ("action", "unit", "second", "asked"))
        forms = unit_forms(unit)
        if second not in ("", "of them", "of those", "more", *forms) or asked not in ("", *forms):
            return None
        context = {"domain": "inventory_count", "operation": "one_change", "frame": "single-owner-count-v1",
                   "unit": forms[1], "action": action, "change_modifier": "more" if second == "more" else ""}
        if match["source"]:
            if action not in RECEIPT_VERBS or match["source"].lower() in NON_DONORS:
                return None
            context.update(frame=TRANSFER_FRAME, action=RECEIPT_VERBS[action], change_modifier="")
        elif match["extra"]:
            # Preserve the scope of the existing single-owner grammar.
            return None
        return CountFrame(match, context, unit)
    match = EXPRESSION.fullmatch(prompt.strip())
    if match:
        unit, second = (str(match[k] or "").lower() for k in ("unit", "second"))
        if second in unit_forms(unit):
            operation = OP_WORD[match["action"].lower()]
            # The result carries the agreed input unit. The integer operator is independent of it.
            return CountFrame(match, {"domain": "integer_expression", "operation": operation,
                                      "frame": "equal-unit-integer-v1"}, unit, operation)
    return None


def observed_value(native, frame):
    if (native.get("route") != "inkling" or native.get("finish_reason") != "eos"
            or not native.get("id") or not native.get("prompt_rows")):
        raise ValueError("A completed native teacher answer is required.")
    return parse_count_claim(native.get("answer") or "", frame)


def parse_count_claim(answer, frame):
    """Grade a visible count after the caller has authenticated its teacher receipt."""
    text = answer.replace("**", "").replace("−", "-").replace("’", "'").strip()
    prefix = r"(?:(?:you(?: would| now| still|'d| will)? have|there (?:is|are|would be)|you(?: are|'re) left with|you end up with)\s+)?"
    suffix = r"(?:\s+(?:left|remaining|in total|now))?[.!]?"
    variants = sorted(set(unit_forms(frame.unit)), key=len, reverse=True)
    unit = r"\s+(?:" + "|".join(map(re.escape, variants)) + ")" if frame.unit else ""
    # A teacher can include a redundant arithmetic witness. Require both
    # quantities, the operation and the stated total to agree with the claim.
    witness = re.fullmatch(r"(.+?)\s*\(\s*(\d+)\s*([+-])\s*(\d+)(?:\s*=\s*(-?\d+))?\s*\)[.!]?", text, FLAGS)
    if witness:
        claim, left, symbol, right, result = witness.groups()
        op = OP_WORD[symbol]
        x, y = frame.inputs
        witness_value = OPS[op](x, y)
        if ((int(left), int(right)) != (x, y) or (result is not None and witness_value != int(result))
                or (frame.explicit and op != frame.explicit)):
            raise ValueError("The teacher's arithmetic witness conflicts with the bound counts.")
        text = claim
    answer = re.fullmatch(prefix + rf"(-?[0-9]+){unit}" + suffix, text, FLAGS)
    if answer and (not witness or int(answer[1]) == witness_value):
        return int(answer[1])
    if witness:
        raise ValueError("The teacher's count disagrees with its arithmetic witness.")
    if frame.explicit:
        x, y = frame.inputs
        op = r"\+" if frame.explicit == "add" else "-"
        equation = re.fullmatch(rf"{x}(?:{unit})?\s*{op}\s*{y}(?:{unit})?\s*=\s*(-?[0-9]+)(?:{unit})?[.!]?", text, FLAGS)
        if equation:
            return int(equation[1])
    raise ValueError("The teacher's visible answer did not verify a single result for the bound inputs.")


def _lookup(store, frame):
    record = store.lookup_execution(frame.context)
    if record or frame.explicit:
        return record
    # Older stores used the literal unit in the initial phrase as their key.
    singular, plural = unit_forms(frame.unit)
    if singular != plural:
        return store.lookup_execution(dict(frame.context, unit=singular))
    return None


def value_of(record, frame):
    graph = record.get("graph") or {}
    nodes = graph.get("nodes", [])
    allowed = {frame.explicit} if frame.explicit else OPS.keys()
    if (len(nodes) != 3 or nodes[:2] != [{"op": "base", "inputs": []}, {"op": "rate", "inputs": []}]
            or graph.get("output") != 2 or nodes[2].get("inputs") != [0, 1] or nodes[2].get("op") not in allowed):
        raise ValueError("The stored graph does not implement the bound two-operand contract.")
    base, delta = frame.inputs
    _, value = execute(graph, {"base": base, "rate": delta, "unit": frame.unit})
    return int(value)


def admit_observation(store, prompt, teacher, call, stage=lambda *args: None):
    frame = bind(prompt)
    if frame is None:
        raise ValueError("Expected a bound integer expression or single-owner count change.")
    value = observed_value(teacher, frame)
    prior = _lookup(store, frame)
    if prior:
        if value_of(prior, frame) != value:
            raise ValueError("The teacher answer conflicts with the existing graph.")
        return {"context": frame.context, "program": prior["program"], "changed": False, "observations": []}

    observations = []
    candidates = {frame.explicit} if frame.explicit else set(OPS)

    def observe(binding, native, result):
        x, y = binding.inputs
        observations.append({"inputs": [x, y], "result": result, "request_id": native["id"],
                             "prompt_positions": native["prompt_rows"], "decode_positions": native.get("decode_rows", 0),
                             "answer_sha256": hashlib.sha256(native["answer"].encode()).hexdigest()})
        candidates.intersection_update(op for op, fn in OPS.items() if fn(x, y) == result)
        if binding.context.get("frame") == TRANSFER_FRAME and result < x:
            raise ValueError("The teacher's count decreased after an incoming transfer.")
        if not candidates or (not frame.explicit and result < 0):
            raise ValueError("No supported inventory or arithmetic operation agrees with the teacher.")

    observe(frame, teacher, value)
    for operands in (p for p in PROBES if p != frame.inputs):
        question = frame.changed_prompt(*operands)
        probe = call(question)
        stage("count_probe", "Check Inkling on changed counts", "executed",
              {"prompt": question, "teacher_request_id": probe["id"], "output": probe.get("answer"),
               "prompt_positions": probe.get("prompt_rows"), "decode_positions": probe.get("decode_rows")})
        binding = bind(question)
        observe(binding, probe, observed_value(probe, binding))
        if len(observations) == 3:
            break
    if len(candidates) != 1:
        raise ValueError("The observations did not identify a unique operation.")
    operation = candidates.pop()
    graph = pack((operation, ("base",), ("rate",)))  # Second positional slot in the binary arithmetic ABI.
    program = [node["op"] for node in graph["nodes"]]
    evidence = {"source": "ordinary Inkling answer plus two changed-input teacher probes",
                "policy": "two-count-induction-v1", "validation": "all three observations agree with the graph",
                "teacher_request_id": teacher["id"], "operand_roles": ["initial_count", "change_count"],
                "observations": observations}
    store.admit(frame.context, program, evidence, graph=graph)
    return {"context": frame.context, "program": program, "changed": True, "observations": observations}


def handle(prompt, store, reference, run, stage, admission, call, budget):
    from moc_native_counting import apply_serve, lib as _cnt_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _cnt_lib().anpm_count_lesson_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 1 and out.value:
            run.pop("artifact_sha256", None)
            apply_serve(take_json(out), run, stage, admission)
            return True
    frame = bind(prompt)
    if frame is None:
        return False
    base, delta = frame.inputs
    run.update(variant="integer_induction", skill=frame.context["domain"],
               bindings={"initial": base, "change": delta, "unit": frame.unit},
               graph={"primitives": {}}, training_junctions=[])
    if frame.context.get("frame") == TRANSFER_FRAME:
        run["bindings"].update(receiver="speaker", source=frame.match["source"], requested_result="current holding")
    run.pop("artifact_sha256", None)
    stage("bind", "Bind two counts and their roles", "ok", {"action": frame.match["action"], **run["bindings"]})
    try:
        record = _lookup(store, frame)
        if record:
            value = value_of(record, frame)
            if value >= 0 or frame.explicit:
                run.update(accepted=True, route="moc", route_kind="anpm_only", execution_route="ANPM only",
                           program=record["program"], answer=frame.format_answer(value))
                admission("hit", "Use learned integer graph", "ok", contract=frame.context)
                for index, node in enumerate(record["graph"]["nodes"]):
                    stage(f"node_count_{index}", ("First count", "Second count", "Evaluate learned operation")[index],
                          "ok", {"node": index, "operation": node["op"], "operand_nodes": node["inputs"],
                                 "value": (base, delta, value)[index]})
                stage("native", "Inkling inference", "skipped", {"teacher_positions": 0})
                stage("finish", "Return computed result", "ok", {"answer": run["answer"]})
                return True
        reason = ("This operation would produce a negative inventory." if record
                  else "No integer graph is admitted for this input frame.")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        record = True  # A damaged graph must not be overwritten by a fallback.
        reason = str(exc)
    admission("miss", "Check the learned graph", "miss", reason=reason)
    started = perf_counter()

    def ask(question):
        return call(question, reference, general_text=True, max_tokens=budget)

    try:
        native = ask(prompt)
    except (OSError, RuntimeError, ValueError) as exc:
        run.update(route="error", reason=str(exc), prompt_rows=None, decode_rows=None)
        stage("native", "Inkling inference", "error", {"error": str(exc)})
        return True
    run.update(answer=native["answer"], native=native, route="inkling", reason=reason,
               ordinary_wall_ms=(perf_counter()-started)*1000, prompt_rows=native["prompt_rows"], decode_rows=native["decode_rows"])
    stage("native", "Inkling inference", "executed", {"request_id": native["id"], "output": native["answer"],
          "prompt_rows": native["prompt_rows"], "decode_rows": native["decode_rows"],
          "stop": native.get("finish_reason"), "llama_cpp_timings": native.get("engine_timings")})
    if record:
        return True

    started = perf_counter()
    probes = []
    def qualify(question):
        result = ask(question)
        probes.append(result)
        return result

    try:
        result = admit_observation(store, prompt, native, qualify, stage)
    except (OSError, RuntimeError, ValueError) as exc:
        admission("rejected", "Integer lesson withheld", "abstain", reason=str(exc))
    else:
        admission("admitted", "Admit the verified integer graph", "ok", **result)
    run["qualification"] = {"elapsed_ms": (perf_counter()-started)*1000, "teacher_calls": len(probes),
                            "prompt_positions": sum(r["prompt_rows"] for r in probes),
                            "decode_positions": sum(r["decode_rows"] for r in probes)}
    return True
