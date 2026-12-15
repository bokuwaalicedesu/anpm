"""Learn percentage request cues from source-grounded and counterfactually checked Inkling answers."""
from fractions import Fraction
import hashlib
import json
import re
import os
import fcntl
import tempfile
import zlib
from pathlib import Path

from moc_percentage import PEOPLE_AND_ITEMS, UNITS, oracle
from moc_teacher_graph import compile_teacher
from moc_temperature import display


PROPOSAL_POLICY = """Solve the user's one-step percentage-change question. Return a single JSON object with these string fields:
base_span: copy the original starting number exactly from the user.
rate_span: copy the percentage number exactly from the user.
unit_span: copy the unit word or currency symbol for the starting quantity exactly from the user (e.g. $).
request_span: copy the words in the question asking for the result, verbatim.
operation: choose remaining (balance after a loss or discount), amount_lost (size of the loss or discount), or increased_final (total after a gain).
result: final numeric answer as a plain decimal.
equation: one numeric arithmetic expression using the original numbers, +, -, *, /, and parentheses, ending with = and the result. No variables, units or percent signs in the equation.
For an ambiguous, inverse, compound, or unrelated task return {"unsupported":true}. Only return JSON. Do not include a worked narrative."""

CHECK_POLICY = """Solve the user's question independently. If it is a fully specified one-step percentage change, answer in exactly two lines. First line: final decimal number and its unit (spell out dollars and euros). Second line: an arithmetic equation using the original numbers or their decimal fractions, +, -, *, / and parentheses, ending with = and the decimal result. No percent signs, variables or commentary. If the result is ambiguous, say so instead."""

OPERATIONS = ("amount_lost", "remaining", "increased_final")


NUMBER = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d{1,7})(?:\.\d{1,4})?(?![\w]|\.\d|,\d)")
PERCENT = re.compile(r"\s*(?:%|percent(?:age)?\b|per\s+cent\b)", re.I)
CURRENCY = {"$": "dollars", "€": "euros", **UNITS}
UNIT_PATTERN = "|".join(re.escape(w) for w in sorted(CURRENCY, key=len, reverse=True))
BEFORE_UNIT = re.compile(r"(?<!\w)(" + UNIT_PATTERN + r")\s*$", re.I)
AFTER_UNIT = re.compile(r"^\s*(" + UNIT_PATTERN + r")(?!\w)", re.I)
QUERY = re.compile(r"\b(?:how much|how many|what(?:'s|’s)?|which|calculate|compute|determine|find|give|report|tell me)\b", re.I)
COUNTER_REQUEST = {
    "remaining": ("amount_lost", "How large was the reduction itself, in the original units?"),
    "amount_lost": ("remaining", "What quantity remains after that reduction, in the original units?"),
    "increased_final": ("amount_lost", "Treat the same percentage as a decrease instead of an increase. How large is the loss itself, in the original units?"),
}


def slots(prompt):
    """Identify structurally explicit amounts before interpreting their meaning."""
    numbers = list(NUMBER.finditer(prompt))
    if len(numbers) != 2 or len(prompt) > 1600 or re.search(r"[-−]\s*\d|\d\s*/\s*\d", prompt):
        raise ValueError("Requires exactly two unsigned scalar literals")
    rates = [idx for idx, m in enumerate(numbers) if PERCENT.match(prompt[m.end():])]
    if len(rates) != 1:
        raise ValueError("Requires one explicit percentage literal")
    rate = numbers[rates[0]]
    base = numbers[1-rates[0]]
    unit = BEFORE_UNIT.search(prompt[:base.start()])
    if not unit:
        unit = AFTER_UNIT.match(prompt[base.end():])
    if not unit:
        raise ValueError("No supported unit adjacent to the starting amount")
    b = base.group().replace(",", "")
    r = rate.group().replace(",", "")
    if not 0 < Fraction(r) <= 100 or Fraction(b) <= 0:
        raise ValueError("Rate or positive initial quantity outside the learning scope")
    return ({"base": b, "rate": r, "unit": CURRENCY[unit[1].casefold()]},
            {"base": base.span(), "rate": rate.span()}, unit[1])


def question(prompt):
    starts = list(QUERY.finditer(prompt))
    if not starts:
        return ""
    # A second question or requested deliverable is left for full inference.
    if len(starts) != 1:
        return ""
    return prompt[starts[0].start():].strip().rstrip(".?!")


def scalar(value):
    if isinstance(value, Fraction):
        return value
    return Fraction(str(value).strip().replace(",", "").removeprefix("$").removeprefix("€"))


def _clean_span(text):
    return " ".join(text.casefold().split())


def proposal(prompt, public_scalar, native_run):
    """Validate an independently answered original question and prove its numerical graph."""
    if (native_run.get("prompt", prompt) != prompt or native_run.get("route") != "inkling" or native_run.get("finish_reason") != "eos"
            or not native_run.get("prompt_rows") or not native_run.get("id")):
        raise ValueError("Incomplete original teacher response")
    content = native_run["answer"].strip()
    code = re.fullmatch(r"\x60{3}(?:json)?\s*(.*?)\s*\x60{3}", content, re.S | re.I)
    try:
        record = json.loads(code[1] if code else content)
    except (TypeError, ValueError) as exc:
        raise ValueError("Teacher did not return a JSON object") from exc
    if not isinstance(record, dict) or record.get("unsupported"):
        raise ValueError("Teacher declined this binding")
    fields = ("base_span", "rate_span", "unit_span", "request_span", "operation", "result", "equation")
    if not all(k in record and isinstance(record[k], (str, int, float)) and type(record[k]) is not bool for k in fields):
        raise ValueError("Incomplete source-grounded proposal")
    record = {k: str(record[k]).strip() for k in fields}
    bindings, offsets, unit = slots(prompt)
    for role in ("base", "rate"):
        phrase = record[role + "_span"]
        match = NUMBER.search(phrase)
        if not match or len(list(NUMBER.finditer(phrase))) != 1 or phrase not in prompt:
            raise ValueError(f"Teacher's {role} quotation was absent or nonnumeric")
        positions = [m.start()+match.start() for m in re.finditer(re.escape(phrase), prompt)]
        if offsets[role][0] not in positions or match[0] != prompt[slice(*offsets[role])]:
            raise ValueError(f"Teacher assigned the wrong {role} span")
    if record["unit_span"] not in prompt or record["unit_span"].casefold() != unit.casefold():
        raise ValueError("Teacher unit must quote the actual quantity marker")
    req = record["request_span"]
    if len(req) < 3 or req not in prompt or req.rstrip(" .?!").casefold() not in question(prompt).casefold():
        raise ValueError("Requested result must quote the question clause")
    operation = record["operation"]
    if operation not in OPERATIONS:
        raise ValueError("Unsupported operation")
    bindings["operation"] = operation
    expected = scalar(public_scalar)
    plausible = [op for op in OPERATIONS if oracle({**bindings, "operation": op}) == expected]
    if plausible != [operation] or scalar(record["result"]) != expected:
        raise ValueError("Publisher scalar and teacher outcome must identify one operation")
    equation = record["equation"]
    if "=" not in equation:
        equation += " = " + display(expected)
    teacher = {**native_run, "answer": f"{display(expected)} {bindings['unit']}\n{equation}"}
    try:
        graph, evidence = compile_teacher(teacher, bindings)
    except (SyntaxError, ArithmeticError) as exc:
        raise ValueError("Unprovable teacher equation") from exc
    evidence.update(teacher_answer_sha256=hashlib.sha256(native_run["answer"].encode()).hexdigest(),
                    source_prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                    teacher_request_span=req, source_scalar=display(expected), observed_equation=record["equation"])
    return {"bindings": bindings, "graph": graph, "evidence": evidence, "spans": record,
            "offsets": {k: list(v) for k, v in offsets.items()}}


def challenges(prompt, proposed):
    bindings = proposed["bindings"]
    # Keep both quantities distinct from the teaching example and avoid equal numerical outcomes.
    for b, r in (("320", "15"), ("600", "8"), ("720", "25")):
        if Fraction(b) != Fraction(bindings["base"]) and Fraction(r) != Fraction(bindings["rate"]):
            break
    changed = prompt
    for role, (start, end) in sorted(proposed["offsets"].items(), key=lambda t: -t[1][0]):
        changed = changed[:start] + {"base": b, "rate": r}[role] + changed[end:]
    other, instruction = COUNTER_REQUEST[bindings["operation"]]
    return [{"kind": "changed_values", "prompt": changed, "bindings": {**bindings, "base": b, "rate": r}},
            {"kind": "changed_request", "prompt": prompt + "\nAnswer this question instead, using the same facts: " + instruction,
             "bindings": {**bindings, "operation": other}}]


def check_equation(run, bindings):
    """Prove a raw teacher equation, including a narrowly supported unit annotation."""
    try:
        graph, evidence = compile_teacher(run, bindings)
    except (ValueError, SyntaxError, ArithmeticError) as strict_error:
        lines = run.get("answer", "").strip().splitlines()
        if len(lines) != 2 or lines[1].count("=") != 1:
            raise ValueError("Counterfactual lacks an independently provable equation") from strict_error
        lhs, rhs = lines[1].split("=")
        marked = list(re.finditer(r"(?<![\w.])([0-9]{1,12}(?:\.[0-9]{1,8})?)\s+([A-Za-z]+)\b", lhs))
        if len(marked) != 1:
            raise ValueError("Counterfactual failed the strict equation grammar") from strict_error
        term = marked[0]
        if (Fraction(term[1]) != Fraction(bindings["base"]) or
                UNITS.get(term[2].casefold()) != bindings["unit"]):
            raise ValueError("Unit annotation did not identify the actual base") from strict_error
        # Force the annotated leaf to be the base by changing that occurrence
        # alone. An accidental match with the percentage or the divisor 100
        # cannot prove the same polynomial when the role is wrong.
        probe = next(v for v in ("373", "419", "557") if v not in (bindings["base"], bindings["rate"]))
        rebound = {**bindings, "base": probe}
        expected = display(oracle(rebound))
        substituted = lhs[:term.start()] + probe + lhs[term.end():]
        normalized = lhs[:term.start()] + term[1] + lhs[term.end():] + "=" + rhs
        try:
            compile_teacher({**run, "answer": f"{expected} {bindings['unit']}\n{substituted} = {expected}"}, rebound)
            graph, evidence = compile_teacher({**run, "answer": lines[0]+"\n"+normalized}, bindings)
        except (ValueError, SyntaxError, ArithmeticError) as exc:
            raise ValueError("The unit-marked leaf could not be proved to represent the base") from exc
        evidence.update(equation_parser="unit_marked_base", raw_equation=lines[1], normalized_equation=normalized,
                        original_base=term[0], symbolic_role_check={"alternate_base": probe, "expected": expected})
    else:
        evidence["equation_parser"] = "strict"
    evidence["teacher_answer_sha256"] = hashlib.sha256(run["answer"].encode()).hexdigest()
    return graph, evidence


def qualify(prompt, proposed, challenge_list, check_runs):
    expected_challenges = challenges(prompt, proposed)
    if challenge_list != expected_challenges or len(check_runs) != len(expected_challenges):
        raise ValueError("A changed-value and a changed-request run are both required")
    used = {proposed["evidence"]["teacher_request_id"]}
    receipts = []
    for item, run in zip(challenge_list, check_runs, strict=True):
        if run.get("id") in used or not run.get("id") or run.get("prompt", item["prompt"]) != item["prompt"]:
            raise ValueError("Requires a distinct teacher request on the exact changed prompt")
        used.add(run["id"])
        try:
            graph, evidence = check_equation(run, item["bindings"])
        except (ArithmeticError, SyntaxError) as exc:
            raise ValueError("Failed counterfactual arithmetic check") from exc
        receipts.append({"kind": item["kind"], "bindings": item["bindings"], "graph": graph, "evidence": evidence})
    signature = features(prompt, proposed["spans"]["request_span"])
    lexical = lexical_features(prompt, proposed["spans"]["request_span"])
    if not signature and not lexical:
        error = ValueError("Counterfactual arithmetic passed but source scope or request cue is unsupported")
        error.checks = receipts
        raise error
    return {**proposed, "checks": receipts, "features": signature, "lexical": lexical}

# These word families describe surface cues. The association from a family in a
# given context to an executable operation comes only from qualified lessons.
HEADS = {
    "payment": r"\b(?:pay(?:s|ing|able|ment)?|paid|owe[ds]?|spend[st]?|spent|costs?|checkout|billed|bill|price|priced|charge[ds]?)\b",
    "savings": r"\b(?:save[ds]?|savings?|saving)\b",
    "loss": r"\b(?:loss|lost|lose[sd]?|removed|discarded|leaked|spilled|reduction|decrease|deducted|markdown)\b",
    "remainder": r"\b(?:remain(?:s|ed|ing|der)?|left|leftover|retained|still (?:in|has|have)|balance)\b",
    "total": r"\b(?:total|altogether|in all|available now|now available|new (?:amount|quantity|size)|now holds)\b",
    "discount": r"\bdiscount\b",
}
PATTERNS = {k: re.compile(v, re.I) for k, v in HEADS.items()}
DIRECTIONS = {
    "decrease": re.compile(r"\b(?:off|discount(?:ed|s)?|coupon|markdown|mark(?:ed)? down|reduc(?:e[ds]?|tion)|decreas(?:e[ds]?)|drop(?:ped|s)?|los(?:t|s|es?)|leak(?:ed|s)?|spil(?:led|t)|discard(?:ed|s)?|shrank|removed|deduct(?:ed|ion)?|save[ds]?|savings?)\b", re.I),
    "increase": re.compile(r"\b(?:tax(?:ed)?|markup|mark(?:ed)? up|rais(?:e[ds]?)|increas(?:e[ds]?)|grew|grows?|rose|gain(?:ed|s)?|surcharge|tip(?:ped)?|interest|appreciat(?:e[ds]?|ion))\b", re.I),
}
BLOCKED = re.compile(
    r"\b(?:or|either|both|unless|except|not|never|might|possibly|unsure|approximately|twice|double[ds]?|"
    r"another|additional|second|combined|compound(?:ed)?|each time|every month|per year|per month|"
    r"half|quarter|third|two|three|four|five|six|seven|eight|nine|ten|convert|ratio|fraction|round(?:ed|ing)?|difference between|"
    r"explain|compare|list|draw|write|translate)\b|(?:\band\b|\bthen\b)\s+(?:report|give|calculate|compute|find|show)|[<>]",
    re.I,
)
REVERSE_QUERY = re.compile(r"\b(?:original|normally|regular|initial|starting|before|percentage|percent|rate|pre[- ]tax|full price)\b", re.I)


def target_head(clause):
    # Conditions can contain the original price or a different action. They are
    # evidence about the scenario, not words that name the requested output.
    core = re.split(r"\b(?:if|after|following|when|given|assuming|with a)\b", clause.casefold(), maxsplit=1)[0]
    if REVERSE_QUERY.search(core):
        return None
    # "How much less did she pay?" asks for the difference. The nearby
    # payment verb alone would turn that question into the final price.
    if re.search(r"\b(?:more|less|extra|discount) (?:did|does|will|would|on|off|from)\b", core):
        return None
    core = re.sub(r"\b(?:loss|reduction|decrease) in (?:the )?price\b", "loss", core)
    matches = {name for name, pattern in PATTERNS.items() if pattern.search(core)}
    if "payment" in matches and matches <= {"payment", "total", "discount"}:
        return "payment"
    if "remainder" in matches and matches <= {"remainder", "total"}:
        return "remainder"
    if len(matches) == 1:
        return matches.pop()
    return None


def scope(prompt):
    """Common whole-prompt guards for both the trained lexical and fixed-family features."""
    if (BLOCKED.search(prompt) or re.search(r"(?:\b(?:about|around|nearly|approximately|roughly|estimated|almost)\s+|~\s*)[$€]?\d", prompt, re.I)
            or prompt.count("?") > 1 or
            re.search(r"\b(?:and|as well as)\b", question(prompt), re.I)):
        return None
    try:
        bindings, offsets, _ = slots(prompt)
    except ValueError:
        return None
    # A previously paid post-discount amount is an endpoint. Learning from a
    # reverse price problem would silently exchange the base and the result.
    prefix = prompt[:offsets["base"][0]].casefold().rstrip(" $€")
    suffix = prompt[offsets["base"][1]:].casefold()
    if (offsets["rate"][0] < offsets["base"][0] and re.search(r"\b(?:paid|pays|paying|charged)\s*$", prefix)
            or re.search(r"(?:discounted|final|sale|reduced|new|resulting|marked[- ]down)\s+(?:price|cost|balance|amount|total|value)\s*(?:is|was|of|=)?\s*$", prefix)
            or re.match(r"\s*(?:dollars?|euros?)?\s+(?:after|including|with tax included)\b", suffix)
            or re.search(r"\b(?:to|at)\s*$", prefix) and re.search(r"\b(?:down|reduced|fell|dropped|rose|increased|up)\s+(?:to|at)\s*$", prefix)):
        return None
    clause = question(prompt)
    if not clause:
        return None
    core = re.split(r"\b(?:if|after|following|when|given|assuming|with a)\b", clause.casefold(), maxsplit=1)[0]
    if REVERSE_QUERY.search(core) or re.search(r"\b(?:more|less|extra)\b", core):
        return None
    directions = [key for key, regex in DIRECTIONS.items() if regex.search(prompt)]
    if len(directions) > 1:
        return None
    # Reject explicit unit conversions or conflicting requested display units.
    unit_words = re.findall(r"(?<!\w)(usd|eur|dollars?|euros?|litres?|liters?|kg|grams?)\b|([$€])", prompt, re.I)
    currencies_or_units = {CURRENCY[(a or b).casefold()] for a,b in unit_words}
    if currencies_or_units - {bindings["unit"]}:
        return None
    family = "money" if bindings["unit"] in ("dollars", "euros") else "quantity"
    return clause, family, directions


def features(prompt, quoted=None):
    selected = scope(prompt)
    if not selected:
        return None
    clause, family, directions = selected
    head = target_head(clause)
    if not head or not directions or (quoted is not None and target_head(quoted) != head):
        return None
    return {"direction": directions[0], "family": family, "head": head}


FUNCTION_WORDS = frozenset("""
a an the how much many what which did do does he she it they him her them his hers their theirs my our your
i we you me us can could should will would is was were are be been have has had that this these those
to at for in of on from by as with and after when then if there its so get got about approximately
percent percentage per cent number amount quantity please calculate find determine tell report give
""".split())
PARTICLES = {"away", "out", "off", "up", "down", "back"}


def _words(text):
    return re.findall(r"[a-z]+(?:'[a-z]+)?", text.casefold())


def _target_words(text, scenario):
    core = re.split(r"\b(?:if|after|following|when|given|assuming|with a)\b", text, maxsplit=1, flags=re.I)[0]
    # An explicitly repeated object in "verb the <object>" can change between
    # examples without changing the output verb. Keep the explicit object if
    # the premise does not establish it, or this would remove the only target.
    entity = re.search(r"\s+(?:the|this|that)\s+([a-z]{2,24})\s*[?.!]*$", core, re.I)
    if entity and re.search(r"\b" + re.escape(entity[1]) + r"\b", scenario, re.I):
        prefix = core[:entity.start()]
        if any(w not in FUNCTION_WORDS for w in _words(prefix)):
            core = prefix
    words = [w for w in _words(core) if w not in FUNCTION_WORDS and w not in CURRENCY]
    if not 1 <= len(words) <= 6 or any(len(w) > 24 for w in words):
        return ""
    return " ".join(words)


def lexical_features(prompt, quoted=None):
    """Learn a literal ordered pair near the percent and in the requested output.

    No source-specific word is assigned to an operation here. Only the receipt
    from the original plus the two independent checks can label the pair.
    """
    selected = scope(prompt)
    if not selected:
        return None
    clause, family, _ = selected
    _, offsets, _ = slots(prompt)
    full_start = list(QUERY.finditer(prompt))[0].start()
    facts = prompt[:full_start]
    target = _target_words(clause, facts)
    if not target or (quoted is not None and _target_words(quoted, facts) != target):
        return None
    rate_start, rate_end = offsets["rate"]
    pct = PERCENT.match(prompt[rate_end:])
    left = re.split(r"[.!?;,\n]", prompt[:rate_start])[-1]
    right = re.split(r"[.!?;,\n]", prompt[rate_end+pct.end():])[0]
    before = _words(left)[-6:]
    after = _words(right)[:6]
    choices = []
    for side, seq in (("before", list(reversed(before))), ("after", after)):
        for idx, word in enumerate(seq):
            if word in FUNCTION_WORDS or word in CURRENCY:
                continue
            if len(word) > 24:
                return None
            if side == "before" and word in PARTICLES and idx+1 < len(seq) and seq[idx+1] not in FUNCTION_WORDS:
                anchor = seq[idx+1] + " " + word
            elif side == "after" and idx+1 < len(seq) and seq[idx+1] in PARTICLES:
                anchor = word + " " + seq[idx+1]
            else:
                anchor = word
            # A tie favors a following word: "a 20% <event>".
            choices.append((idx, 0 if side == "after" else 1, side + ":" + anchor))
            break
    if not choices:
        return None
    return {"direction": "literal:" + min(choices)[2], "family": family, "head": target}


class Router:
    """Persistent, monotone evidence table. Conflicting labels cause abstention."""
    MAGIC = b"APBR\\x02"
    VOCAB = (tuple(DIRECTIONS), ("money", "quantity"), tuple(HEADS), OPERATIONS)

    def __init__(self):
        # Each rule carries source-question digests. Full observations live in the lesson journal.
        self.rules = {}

    def learn(self, qualified):
        if ([c["kind"] for c in qualified["checks"]] != ["changed_values", "changed_request"]
                or not qualified["evidence"].get("teacher_request_id")):
            raise ValueError("Requires a qualified original and both counterfactual receipts")
        origin = bytes.fromhex(qualified["evidence"]["source_prompt_sha256"])
        if len(origin) != 32:
            raise ValueError("Invalid source digest")
        for f in (qualified["features"], qualified["lexical"]):
            if f:
                rule = (f["direction"], f["family"], f["head"], qualified["bindings"]["operation"])
                self.rules.setdefault(rule, set()).add(origin)

    def bind(self, prompt):
        keys = {(f["direction"], f["family"], f["head"])
                for f in (features(prompt), lexical_features(prompt)) if f}
        labels = {op for *key, op in self.rules if tuple(key) in keys}
        if len(labels) != 1:
            return None
        bindings = slots(prompt)[0]
        bindings["operation"] = labels.pop()
        if bindings["unit"] in PEOPLE_AND_ITEMS and (Fraction(bindings["base"]).denominator != 1 or oracle(bindings).denominator != 1):
            return None
        return bindings

    def pack(self):
        data = bytearray(self.MAGIC)
        dirs, families, heads, ops = self.VOCAB
        for (direction, family, head, op), origins in sorted(self.rules.items()):
            if direction.startswith("literal:"):
                src = direction.removeprefix("literal:").encode("ascii")
                dst = head.encode("ascii")
                data.extend([255, families.index(family), len(src), ops.index(op), len(dst)])
                data.extend(src + dst)
            else:
                data.extend([dirs.index(direction), families.index(family), heads.index(head), ops.index(op)])
            data.extend(len(origins).to_bytes(2, "little"))
            for digest in sorted(origins):
                data.extend(digest)
        return bytes(data) + zlib.crc32(data).to_bytes(4, "little")

    @classmethod
    def load(cls, path):
        data = Path(path).read_bytes()
        if (len(data) < len(cls.MAGIC) + 4 or not data.startswith(cls.MAGIC) or
                zlib.crc32(data[:-4]) != int.from_bytes(data[-4:], "little")):
            raise ValueError("Invalid public binding checkpoint header or checksum")
        i, end = len(cls.MAGIC), len(data)-4
        dirs, families, heads, ops = cls.VOCAB
        model = cls()
        def read(n):
            nonlocal i
            if i+n > end:
                raise ValueError("Truncated public binding checkpoint")
            i += n
            return data[i-n:i]
        try:
            while i < end:
                d, f, h, o = read(4)
                if d == 255:
                    target_length = read(1)[0]
                    direction = "literal:" + read(h).decode("ascii")
                    head = read(target_length).decode("ascii")
                    if not re.fullmatch(r"literal:(?:before|after):[a-z' ]+", direction) or not re.fullmatch(r"[a-z' ]+", head):
                        raise ValueError("Invalid lexical rule")
                else:
                    direction, head = dirs[d], heads[h]
                rule = (direction, families[f], head, ops[o])
                n = int.from_bytes(read(2), "little")
                if n == 0 or rule in model.rules:
                    raise ValueError("Missing evidence or duplicate rule")
                model.rules[rule] = {read(32) for _ in range(n)}
                if len(model.rules[rule]) != n:
                    raise ValueError("Duplicate source evidence")
        except (IndexError, UnicodeError) as exc:
            raise ValueError("Invalid public binding checkpoint record") from exc
        return model

    def dump(self, path):

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with (path.parent / (path.name + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                for rule, origins in self.load(path).rules.items():
                    self.rules.setdefault(rule, set()).update(origins)
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+".", delete=False) as f:
                temp = Path(f.name)
                try:
                    f.write(self.pack())
                    f.flush()
                    os.fsync(f.fileno())
                    os.replace(temp, path)
                    fd = os.open(path.parent, os.O_DIRECTORY)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
                finally:
                    temp.unlink(missing_ok=True)
