"""Persist teacher-qualified language bindings for the ordered-choice graph.

The indexed key covers every literal token and every sentence boundary. A
small instruction vector selects which numeral supplies each operand and
which numerals must stay fixed. Learned records point to the existing graph.
"""
from dataclasses import dataclass
from hashlib import sha256
import re

from moc_context_links import contract_id, remember
from moc_ram import encode
from moc_repeated_choices import CONTRACT, Dimensions

MAX_TEXT = 1200
MAX_TOKENS = 240
MAX_NUMERALS = 12
CHOICE = 128
SLOT = 129
FORMAT = "choice-role-operands.v1"
POLICY = "complete-source-spans-v1"
_SMALL = ("zero one two three four five six seven eight nine ten eleven twelve "
          "thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_WORDS = {w: i for i, w in enumerate(_SMALL)}
for tens, word in ((20, "twenty"), (30, "thirty")):
    _WORDS[word] = tens
    for i in range(1, 10):
        _WORDS[word + " " + _SMALL[i]] = tens + i
_NAMES = "|".join(re.escape(w).replace(r"\ ", r"[- ]") for w in sorted(_WORDS, key=len, reverse=True))
_NUMERIC = re.compile(r"(?<!\w)(?:[0-9]+|" + _NAMES + r")(?!\w)", re.I)
_LITERAL = re.compile(r"[^\W\d_]+|\d+|[^\s]", re.UNICODE)
_PUNCTUATION = str.maketrans({"’": "'", "‘": "'", "–": "-", "‑": "-"})


def number_spans(prompt):
    """Bounded cardinal values with offsets in the unchanged source text."""
    if not isinstance(prompt, str) or len(prompt) > MAX_TEXT:
        return []
    result = []
    for match in _NUMERIC.finditer(prompt):
        raw = match[0]
        if raw.isascii() and raw.isdigit():
            # A count frame cannot accept a huge input or silently change the
            # meaning of a leading-zero identifier into an integer.
            if len(raw) > 2 or len(raw) > 1 and raw.startswith("0"):
                return []
            value = int(raw)
        else:
            value = _WORDS[raw.lower().replace("-", " ")]
        result.append(dict(start=match.start(), end=match.end(), text=raw, value=value))
        if len(result) > MAX_NUMERALS:
            return []
    return result


@dataclass(frozen=True)
class _Token:
    key: str
    start: int
    end: int
    value: int | None = None


def _tokens(prompt):
    numbers = number_spans(prompt)
    if not numbers or any(ord(ch) < 32 and not ch.isspace() for ch in prompt):
        return []
    tokens = []
    at = 0
    for number in numbers:
        for match in _LITERAL.finditer(prompt, at, number["start"]):
            tokens.append(_Token("w" + match[0].casefold().translate(_PUNCTUATION), *match.span()))
        tokens.append(_Token("#", number["start"], number["end"], number["value"]))
        at = number["end"]
    for match in _LITERAL.finditer(prompt, at):
        tokens.append(_Token("w" + match[0].casefold().translate(_PUNCTUATION), *match.span()))
    return tokens if len(tokens) <= MAX_TOKENS else []


def _frame(prompt):
    tokens = _tokens(prompt)
    if not tokens:
        return None
    # A single complete question at one end may be moved to the other end.
    # Preserve the order of statements and the exact language of the question.
    clauses, clause = [], []
    for token in tokens:
        if token.key in ("w.", "w?"):
            if clause:
                clauses.append((token.key, clause))
            clause = []
        else:
            clause.append(token)
    if clause:
        clauses.append(("w.", clause))
    questions = [i for i, (mark, _) in enumerate(clauses) if mark == "w?"]
    if len(questions) == 1 and questions[0] == len(clauses) - 1:
        clauses.insert(0, clauses.pop())
    ordered = [token for _, content in clauses for token in content]
    signature = [(mark, [token.key for token in content]) for mark, content in clauses]
    language_id = sha256(encode(signature)).hexdigest()
    return ordered, {"domain":"basic_math", "operation":"bind_ordered_choice_roles",
                     "policy":POLICY, "language_id":language_id}


def _bounds(span):
    if isinstance(span, dict):
        span = span["start"], span["end"]
    if (not isinstance(span, (list, tuple)) or len(span) != 2
            or any(type(i) is not int for i in span)):
        raise ValueError("A learned role must identify a source span.")
    return tuple(span)


def _locations(value):
    if isinstance(value, list) and value and not isinstance(value[0], int):
        return [_bounds(piece) for piece in value]
    return [_bounds(value)]


def _source(prompt, selected):
    return {"start":selected.start, "end":selected.end, "source":prompt[selected.start:selected.end]}


def _instructions(prompt, tokens, choices, slots, fixed_roles):
    numbers = [v for v in tokens if v.value is not None]
    codes = [n.value for n in numbers]
    enum_count = first = last = 0
    roles = {}
    for name, supplied, tag in (("choices", choices, CHOICE), ("slots", slots, SLOT)):
        if isinstance(supplied, dict) and supplied.get("kind") == "enumeration":
            start, end = _bounds(supplied)
            matches = [i for i,t in enumerate(tokens) if start <= t.start and t.end <= end]
            items = supplied.get("items")
            if (name != "choices" or not matches or
                    tokens[matches[0]].start != start or tokens[matches[-1]].end != end or
                    matches != list(range(matches[0], matches[-1] + 1)) or
                    not isinstance(items, (tuple, list)) or not 2 <= len(items) <= 32 or
                    supplied.get("value") != len(items) or not all(isinstance(s, str) and s.strip() for s in items) or
                    len({s.strip().casefold() for s in items}) != len(items)):
                raise ValueError("The enumerated source and teacher's distinct alternatives disagree.")
            selected_text = prompt[start:end].strip().casefold()
            # Only a literal list of unique single alternatives counts as an
            # observed set. Quantifiers and other words cannot be silently dropped.
            alternatives = r"\s*(?:,\s*(?:or\s+)?|\bor\s+)\s*".join(
                re.escape(item.strip().casefold()) for item in items)
            if not re.fullmatch(alternatives, selected_text):
                raise ValueError("Listed alternatives do not exactly cover their source.")
            enum_count, first, last = len(items), matches[0], matches[-1]
            roles[name] = enum_count
            continue
        locations = set(_locations(supplied))
        matched = [i for i,n in enumerate(numbers) if (n.start,n.end) in locations]
        if not matched or len(matched) != len(locations):
            raise ValueError("Teacher's operand is not a complete cardinal in this source.")
        if any(codes[i] >= CHOICE for i in matched) or len({numbers[i].value for i in matched}) != 1:
            raise ValueError("Role labels overlap or disagree about a repeated operand.")
        declared = supplied if isinstance(supplied, list) and supplied and isinstance(supplied[0], dict) else [supplied]
        for piece in declared:
            if isinstance(piece, dict):
                n = next(n for n in numbers if (n.start, n.end) == _bounds(piece))
                if piece.get("value", n.value) != n.value or piece.get("text", prompt[n.start:n.end]) != prompt[n.start:n.end]:
                    raise ValueError("The teacher's proposed operand disagrees with its source span.")
        roles[name] = numbers[matched[0]].value
        for i in matched:
            codes[i] = tag
    Dimensions(**roles)
    if not set(fixed_roles).issubset(roles):
        raise ValueError("Invalid pinned role.")
    return bytes([enum_count,first,last,roles["choices"] if "choices" in fixed_roles else 0,
                  roles["slots"] if "slots" in fixed_roles else 0,*codes])


PIN_FORMAT = "choice-role-pin.v1"
RECHECK_FORMAT = "choice-role-recheck.v1"
VARIABLE_FORMAT = "choice-role-variable.v1"
_NAMES_BY_INDEX = ("choices", "slots")


def _guard_contract(rule, mask):
    return {"domain":"basic_math", "operation":"choice_role_dependency", "rule":rule, "mask":mask}


def _recheck_contract(rule, role, value):
    return {"domain":"basic_math", "operation":"choice_role_recheck", "rule":rule, "role":role, "value":value}


def _variable_contract(rule, role):
    return {"domain":"basic_math","operation":"choice_role_variable","rule":rule,"role":role}


def _read_guards(store, rule):
    pins = [0, 0]
    for mask in (1, 2, 3):
        row = store.lookup_execution(_guard_contract(rule, mask))
        if row is None:
            continue
        program = row.get("program", [])
        if len(program) != 2 or program[0] != PIN_FORMAT:
            raise ValueError("Unrecognized learned role guard.")
        values = bytes.fromhex(program[1])
        if len(values) != 2 or sum(1 << i for i, x in enumerate(values) if x) != mask:
            raise ValueError("Invalid role guard.")
        for i,v in enumerate(values):
            if v and pins[i] not in (0, v):
                raise ValueError("Incompatible dependency evidence.")
            if v:
                pins[i] = v
    return pins


def _variable_proof(rule, name, proof, eligible_source, observed_values, teacher_id):
    i = _NAMES_BY_INDEX.index(name)
    if (not isinstance(proof,dict) or proof.get("target_contract_id") != contract_id(CONTRACT)
            or proof.get("source_form_id") != rule or proof.get("source_independent") is not True
            or proof.get("no_secondary_dependency") is not True or
            [proof.get("source_choices"),proof.get("source_slots")] != list(observed_values)):
        raise ValueError("Symbolic supervision lacks a matching source, target or independent role.")
    clause = proof.get("source_clause")
    if not isinstance(clause,str) or not clause.strip() or not eligible_source(clause):
        raise ValueError("The symbolic source clause must contain the original operand.")
    contrasts = proof.get("contrasts")
    witnesses = proof.get("witnesses")
    if not isinstance(contrasts,list) or len(contrasts) != 2 or not isinstance(witnesses,list) or len(witnesses)!=4:
        raise ValueError("Source permission requires two scope contrasts and four numerical checks.")
    changed = []
    ids = [teacher_id, proof.get("symbolic_request_id"), *contrasts]
    for witness in witnesses:
        value = witness.get("value")
        values = list(observed_values)
        values[i] = value
        dims = Dimensions(*values)
        expected = dims.choices ** dims.slots
        if (value==observed_values[i] or witness.get("expected")!=expected or
                witness.get("observed")!=expected or not witness.get("teacher_id")):
            raise ValueError("A variable-role witness failed source-specific verification.")
        ids.append(witness["teacher_id"])
        changed.append(value)
    if (len(set(changed))!=4 or changed[-1]!=proof.get("heldback_value") or
            not all(isinstance(v,str) and v for v in ids) or len(ids)!=len(set(ids))):
        raise ValueError("The held-back role change and native IDs must be independent.")


def _record_changes(store, rule, old, new, evidence, observed_values, role_sources):
    if len(old) != len(new) or old[:3] != new[:3] or old[5:] != new[5:]:
        raise ValueError("Incompatible role labels for the same complete source form.")
    previous = _read_guards(store, rule)
    additions = [0, 0]
    dependent = set(evidence.get("dependent_roles", ()))
    if not dependent.issubset(evidence.get("fixed_roles", ())):
        raise ValueError("A dependent role must have a source-qualified fixed value.")
    for i,name in enumerate(_NAMES_BY_INDEX):
        pin = new[3+i]
        if pin and old[3+i] not in (0,pin) or pin and previous[i] not in (0,pin):
            raise ValueError("Conflicting numerical values for a dependent role.")
        if pin and (not old[3+i] or name in dependent) and not previous[i]:
            additions[i] = pin

    exceptions = []
    for name, proofs in evidence.get("requalified_values", {}).items():
        if name not in _NAMES_BY_INDEX or not isinstance(proofs, list):
            raise ValueError("Invalid numerical requalification.")
        i = _NAMES_BY_INDEX.index(name)
        if not old[3+i] or previous[i] or additions[i] or name in dependent:
            continue
        verified = {}
        for witness in proofs:
            n, ident = witness["value"], witness["teacher_id"]
            if type(n) is not int or not ident or n==old[3+i]:
                raise ValueError("Requalification needs a new source value and teacher receipt.")
            values = list(observed_values)
            values[i] = n
            dims = Dimensions(*values)
            expected = dims.choices ** dims.slots
            if witness.get("expected") != expected or witness.get("observed") != expected:
                raise ValueError("Changed source failed independent numerical verification.")
            verified[n] = ident
        if len(verified) < 2 or len(set(verified.values())) != len(verified):
            raise ValueError("Requalification requires distinct changed values and native receipts.")
        exceptions.extend((name,n) for n in verified)
    released = []
    for name, proof in evidence.get("variable_roles", {}).items():
        if name not in _NAMES_BY_INDEX:
            raise ValueError("Unknown variable role.")
        i = _NAMES_BY_INDEX.index(name)
        if not old[3+i] or previous[i] or additions[i] or name in dependent:
            continue
        _variable_proof(rule, name, proof, role_sources[name], observed_values, evidence["teacher_request_id"])
        released.append(name)
    if any(additions):
        mask = sum(1 << i for i, v in enumerate(additions) if v)
        guard = _guard_contract(rule,mask)
        store.admit(guard, [PIN_FORMAT,bytes(additions).hex()],evidence)
    for name,n in exceptions:
        store.admit(_recheck_contract(rule,name,n),[RECHECK_FORMAT],evidence)
    for name in released:
        store.admit(_variable_contract(rule,name),[VARIABLE_FORMAT],evidence)
    return {"tightened":dict((name,val) for name,val in zip(_NAMES_BY_INDEX,additions) if val),
            "requalified":exceptions, "variable":released}


def admit_form(store, prompt, choices_span, slots_span, evidence):
    """Publish a qualified binding and link it to the ordinary numerical contract."""
    frame = _frame(prompt)
    if not frame or not isinstance(evidence, dict) or not evidence.get("teacher_request_id") or not evidence.get("proof"):
        raise ValueError("A learned form requires bounded source text and a teacher proof.")
    graph = store.lookup_execution(CONTRACT)
    if not graph or not graph.get("numeric_qualified"):
        raise ValueError("The underlying choice graph must be independently admitted.")
    tokens, contract = frame
    code = _instructions(prompt, tokens, choices_span, slots_span, evidence.get("fixed_roles", ()))
    program = [FORMAT, code.hex()]
    record = store.lookup_execution(contract)
    rule_id = contract_id(contract)
    updates = {}
    def grounded_clause(locations, clause):
        start = prompt.find(clause)
        if start < 0 or prompt.find(clause,start+1) >= 0:
            return False
        return any(start <= a and b <= start+len(clause) for a,b in _locations(locations))
    from functools import partial
    role_sources = {"choices":partial(grounded_clause,choices_span), "slots":partial(grounded_clause,slots_span)}
    if record:
        old = record.get("program", ())
        if len(old) != 2 or old[0] != FORMAT:
            raise ValueError("An incompatible router already occupies this contract.")
        any_role = _instructions(prompt, tokens, choices_span, slots_span, ("choices","slots"))
        updates = _record_changes(store,rule_id,bytes.fromhex(old[1]),code,evidence,any_role[3:5],role_sources)
        program = old
    else:
        # Validate and persist initial dependencies before publishing an executable
        # frame. An interrupted write may leave an inert guard, never a permissive rule.
        if evidence.get("dependent_roles") or evidence.get("variable_roles") or evidence.get("requalified_values"):
            any_role = _instructions(prompt, tokens, choices_span, slots_span, ("choices","slots"))
            updates = _record_changes(store,rule_id,code,code,evidence,any_role[3:5],role_sources)
        store.admit(contract, program, evidence)
    if getattr(store, "path", None) is not None:
        remember(store.path, contract, "choices_and_slots", CONTRACT, "SourceSpans", "OrderedChoiceInputs")
    return {"decision":"verified" if record else "admitted", "contract_id":contract_id(contract),
            "target_contract_id":contract_id(CONTRACT), "program":program, "form":contract, **updates}


def resolve_form(store, prompt):
    """None means no matching record. A matched record returns a binding or an authoritative veto."""
    frame = _frame(prompt)
    if not frame:
        return None
    tokens, contract = frame
    row = store.lookup_execution(contract)
    if not row:
        return None
    rule_id = contract_id(contract)
    decision = _decode_form(store, prompt, tokens, row, rule_id)
    if decision is None:
        return None, {"kind":"choice_role_guard", "rule_id":rule_id,
                      "reason":"The source values do not satisfy the complete learned wording record."}
    return decision


def lookup_form(store, prompt):
    """Return valid numerical bindings for teaching callers that only need successful matches."""
    decision = resolve_form(store, prompt)
    return decision if decision is not None and decision[0] is not None else None


def _decode_form(store, prompt, tokens, row, rule_id):
    program = row.get("program", ())
    if len(program) != 2 or program[0] != FORMAT or not isinstance(program[1], str):
        return None
    try:
        code = bytes.fromhex(program[1])
    except ValueError:
        return None
    numbers = [v for v in tokens if v.value is not None]
    if len(code) != 5 + len(numbers):
        return None
    enum_count, first, last, choices_pin, slots_pin = code[:5]
    roles = {}
    if enum_count:
        if not (2 <= enum_count <= 32 and first <= last < len(tokens)):
            return None
        a, b = tokens[first].start, tokens[last].end
        if a >= b:
            return None
        roles["choices"] = {"kind":"listed_alternatives", "value":enum_count,
                            "start":a, "end":b, "source":prompt[a:b]}
    for n, tag in zip(numbers, code[5:]):
        if tag == CHOICE or tag == SLOT:
            name = "choices" if tag == CHOICE else "slots"
            if name in roles and (roles[name]["value"] != n.value or roles[name]["kind"] != "count"):
                return None
            roles[name] = {"kind":"count", "value":n.value, **_source(prompt,n)}
        elif tag != n.value:
            return None
    if roles.keys() != {"choices","slots"}:
        return None
    try:
        guards = _read_guards(store, rule_id)
    except ValueError:
        return None
    for name,baseline,guard in zip(_NAMES_BY_INDEX,(choices_pin,slots_pin),guards):
        value = roles[name]["value"]
        if guard and guard != value:
            return None, {"kind":"choice_role_guard","rule_id":rule_id,"role":name,"observed":value,
                          "required":guard,"reason":"Another reference in the learned wording fixes this operand."}
        if baseline and baseline != value:
            general = store.lookup_execution(_variable_contract(rule_id,name))
            if not general or general.get("program") != [VARIABLE_FORMAT]:
                override = store.lookup_execution(_recheck_contract(rule_id,name,value))
                if not override or override.get("program") != [RECHECK_FORMAT]:
                    return None, {"kind":"choice_role_guard","rule_id":rule_id,"role":name,"observed":value,
                                  "required":baseline,"reason":"This operand change has no verified permission."}
    try:
        dims = Dimensions(roles["choices"]["value"], roles["slots"]["value"])
    except ValueError:
        return None
    return dims, {"kind":"learned_choice_roles", "rule_id":rule_id,
                  "target_contract_id":contract_id(CONTRACT), "operation":CONTRACT["operation"], **roles}
