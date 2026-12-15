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
    return call(folder, "family", instruction, prompt, obj({
        "task": {"type":"string", "enum":[*FAMILIES,"OTHER"]},
        "first":STRING, "second":STRING}))


def words(folder, family, prompt):
    """Every accepted phrase needs both an author and a consequence check."""
    roles = FAMILIES[family]
    assignments = defaultdict(list)
    uid, source = call(folder, "source", "For each property copy the smallest exact word or phrase "
                       "from the problem that supplies it. Omit numbers. Use an empty string if absent. "
                       "A mathematical symbol can be a phrase.",
                       json.dumps({k:ROLES[k] for k in roles})+"\n"+prompt, obj({k:STRING for k in roles}))
    def offer(text, role, author):
        text = " ".join(text.casefold().split())
        if re.fullmatch(r"[a-z]+(?:[ '-][a-z]+){0,5}",text):
            assignments[text].append((role,author))
    for key in roles:
        if source[key].casefold() in prompt.casefold():
            offer(source[key],key,uid)
        authors = [
            "Write common short equivalents, using the vocabulary of elementary math textbooks.",
            "Use everyday wording a student might say casually. Include the most common and shortest variants.",
        ]
        for view, style in enumerate(authors):
            author, entries = call(folder, f"author-{key}-{view}",
                "Write ten short expressions, one to five words long, for the indicated role in this "
                "problem. Do not give an answer, numbers or a full sentence. Include any required "
                "trailing preposition. "+style, prompt+"\nRole: "+ROLES[key],
                obj({f"w{i}":STRING for i in range(10)}))
            for phrase in entries.values():
                offer(phrase,key,author)
    negative, expressions = call(folder,"alternatives", "Give eight short phrases which would CHANGE "
        "the operation, comparison or output in this problem. No numbers.",prompt,obj({f"n{i}":STRING for i in range(8)}))
    for phrase in expressions.values():
        offer(phrase,"OTHER",negative)
    records = {p:dict(authors=v, votes=[]) for p,v in assignments.items()}
    for view, meaning in enumerate([ROLES,APPLICATIONS]):
        texts = sorted(records)
        random.Random(view).shuffle(texts)
        instructions = "Assign each English fragment to its precise mathematical meaning. "
        instructions += "Ambiguous/incomplete, opposite or merely related meanings are OTHER. "
        instructions += "\n".join(f"{key}: {meaning[key]}" for key in roles)
        choice = {"type":"string","enum":[*roles,"OTHER"]}
        for i in range(0,len(texts),7):
            block = {f"p{j}":w for j,w in enumerate(texts[i:i+7])}
            reviewer, verdict = call(folder,f"audit-{view}-{i}",instructions,json.dumps(block),
                                    obj({name:choice for name in block}))
            for name,fragment in block.items():
                records[fragment]["votes"].append((verdict[name],reviewer))
    for entry in records.values():
        verdicts = {role for role,_ in entry["votes"] + entry["authors"]}
        entry["role"] = next(iter(verdicts)) if len(verdicts)==1 else "OTHER"
    _save(folder/"word-readings.json", records)
    return {key:sorted(p for p,r in records.items() if r["role"]==key) for key in roles}
