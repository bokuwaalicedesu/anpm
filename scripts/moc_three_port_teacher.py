"""Portable, independently metered three-input lessons. Stored evidence is replayable."""

import hashlib
import json
import re
from pathlib import Path

from moc_connected_teacher import request_teacher, teacher_configuration, valid_meter
from moc_count_guard_language import obj, STRING
from moc_ram_guard import require_headroom
from moc_router_cycle import _save


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def directory(store, question):
    identity = sha(json.dumps(teacher_configuration(), sort_keys=True))
    return Path(store.path) / "three-port-lessons.v1" / identity / sha(question)


def call(folder, name, instruction, prompt, schema=None):
    record = dict(instruction=instruction, prompt=prompt, schema=schema)
    path = folder / (name + ".json")
    if not path.is_file():
        require_headroom()
        native = request_teacher(
            [
                dict(role="system", content=instruction),
                dict(role="user", content=prompt),
            ],
            max_tokens=1700,
            response_schema=schema,
        )
        _save(path, dict(**record, native=native))
    else:
        payload = json.loads(path.read_bytes())
        native = payload.pop("native")
        if payload != record:
            raise ValueError("The saved exercise belongs to another question.")
    if (
        not native.get("id")
        or not valid_meter(native)
        or native.get("teacher_identity") != teacher_configuration()
        or native.get("finish_reason") not in ("eos", "stop")
    ):
        raise ValueError("Missing complete, metered evidence for " + name)
    return native["id"], (json.loads(native["answer"]) if schema else native["answer"])


def annotate(folder, question):
    instruction = (
        "Read the whole question. Identify the precise roles of its three numerical "
        "inputs in order of appearance. Give each a distinct short descriptive label "
        "using only letters and spaces. Include names when needed. "
        "Give the requested physical unit as a single word. "
        "Verbatim quote a short decisive condition that changes the calculation "
        "if reversed. Supply its opposite as a short natural replacement clause. "
        "Report unclear if the goal, scope, assumptions or meanings are ambiguous."
    )
    return call(
        folder,
        "annotation",
        instruction,
        question,
        obj(
            dict(
                first=STRING,
                second=STRING,
                third=STRING,
                unit=STRING,
                condition=STRING,
                opposite=STRING,
                judgment=dict(type="string", enum=["clear", "unclear"]),
            )
        ),
    )


def solve(folder, tag, text):
    instruction = (
        "Solve the whole question independently. Show a short calculation. End with "
        "a separate line RESULT = <integer> <unit> if all information suffices "
        "for one exact answer. If information is missing or incompatible, end "
        "with RESULT = UNSPECIFIED. Never assume omitted conditions."
    )
    uid, answer = call(folder, tag, instruction, text)
    cleaned = answer.strip().replace("**", "")
    # A model can emit the same terminal line twice even without whitespace.
    # Only collapse an exactly repeated marker with identical value and unit.
    cleaned = re.sub(r"(RESULT = -?[0-9]{1,13} [a-z]+)\s*\1\Z", r"\1", cleaned)
    cleaned = "\n".join(line.rstrip() for line in cleaned.splitlines())
    middle = len(cleaned) // 2
    if cleaned[:middle] == cleaned[middle:]:
        cleaned = cleaned[:middle]
    if tag == "ambiguous":
        parts = re.split(r"\bRESULT\s*=\s*", cleaned)
        if len(parts) == 2:
            match = re.fullmatch(
                r"(-?[0-9]{1,13}) ([a-z]+) or (-?[0-9]{1,13}) ([a-z]+)\.?", parts[1]
            )
            if match:
                return dict(
                    id=uid,
                    prompt=text,
                    value=None,
                    unit=None,
                    alternatives=[(int(match[1]), match[2]), (int(match[3]), match[4])],
                )
    last = re.search(
        r"(?:^|\n)\s*RESULT\s*=\s*(?:(-?[0-9]{1,13})\s+([A-Za-z]+)|UNSPECIFIED)\.?\s*$",
        cleaned,
        flags=re.I,
    )
    if not last or len(re.findall(r"\bRESULT\s*=", cleaned, re.I)) != 1:
        raise ValueError("The independent answer did not end in one result for " + tag)
    return dict(
        id=uid,
        prompt=text,
        unit=last[2] and last[2].lower(),
        value=None if last[1] is None else int(last[1]),
    )


def polarity(question, proposal):
    supplied = []
    for name in ("condition", "opposite"):
        text = proposal[name]
        if not re.fullmatch(r"[A-Za-z][A-Za-z ,'-]{2,79}", text):
            raise ValueError("Unsupported condition label.")
        supplied.append(text)
    yes, no = supplied
    if not question.count(yes):
        yes, no = no, yes
    if question.count(yes) != 1 or question.count(no):
        raise ValueError("Condition is not grounded uniquely.")
    return yes, no


def contrast(folder, question, yes, no):
    unknown = question.replace(yes, yes + " or " + no + " (which one is unknown)")
    return solve(folder, "ambiguous", unknown)


def goal_pair(folder, prompt):
    system = (
        "Rewrite JUST this final question. If it requests a SUM, ask for the "
        "ABSOLUTE DIFFERENCE instead. If it requests the DIFFERENCE, ask for "
        "the SUM instead. Change as few words as possible. Preserve all "
        "subjects and numbers. Do not answer."
    )
    end = prompt.rsplit(".", 1)[-1].strip()
    if not end or len(end) > 240:
        raise ValueError("No short goal anchored in the prompt.")
    uid, answer = call(folder, "goal-revision", system, end, obj(dict(question=STRING)))
    left = end.split()
    right = answer["question"].split()
    while left and right and left[-1] == right[-1]:
        left.pop()
        right.pop()
    while left and right and left[0] == right[0]:
        left.pop(0)
        right.pop(0)
    return uid, polarity(
        prompt, dict(condition=" ".join(left), opposite=" ".join(right))
    )
