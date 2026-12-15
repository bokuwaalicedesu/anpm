"""Qualify a teacher's quantity expression and execute its packed ordered operands."""
import ast
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
import re

from moc_connected_teacher import request_teacher, valid_meter
from moc_context_links import contract_id
from moc_count_lesson import unit_forms
from moc_ram import numeric_receipt_qualified
from moc_teacher_graph import FUNCTION, SCHEMA, pack


ROLES = ("whole", "per_unit", "share")
OPERATORS = {ast.Mult: "multiply", ast.Div: "divide"}
PROPOSAL = {
    "type": "object", "additionalProperties": False, "required": ["expression"],
    "properties": {"expression": {"type": "string", "maxLength": 96}},
}
WORKED_COUNT = {
    "type": "object", "additionalProperties": False, "required": ["arithmetic", "selected_units", "unit"],
    "properties": {"arithmetic": {"type":"string","minLength":1,"maxLength":320},
                   "selected_units": {"type":"integer","minimum":0},
                   "unit": {"type":"string","minLength":1,"maxLength":35}},
}
# These are altered training cases. Independent test cases are kept outside this module.
WITNESSES = ((3200, 50, Fraction(1, 4)), (2100, 75, Fraction(3, 4)))
REPAIR_WITNESS = (1728, 48, Fraction(2, 3))
TWO_COUNTS = {"type":"object","additionalProperties":False,"required":["total_units","selected_units"],
              "properties":{name:{"type":"integer","minimum":0} for name in ("total_units","selected_units")}}


def expression_graph(expression):
    """Only three named leaves, multiplication, division and parentheses enter storage."""
    if not isinstance(expression, str) or not 1 <= len(expression) <= 96:
        raise ValueError("Missing or oversized teacher expression.")
    try:
        root = ast.parse(expression.strip(), mode="eval").body
    except SyntaxError as exc:
        raise ValueError("The teacher expression is not valid arithmetic.") from exc
    leaves = []

    def tree(node):
        if isinstance(node, ast.Name) and node.id in ROLES:
            leaves.append(node.id)
            return (node.id,)
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            return (OPERATORS[type(node.op)], tree(node.left), tree(node.right))
        raise ValueError("Unbound operand or unsupported operator in teacher expression.")

    graph = pack(tree(root))
    if Counter(leaves) != Counter(ROLES):
        raise ValueError("Each independently bound role must occur exactly once.")
    _prove(graph)
    return graph


def _prove(graph):
    """The unit count scales with total and share and inversely with measure per unit.

    This is an exact monomial identity over positive measured quantities and shares
    in [0,1]. A denominator depending on share would be undefined at zero.
    """
    if graph.get("schema") != SCHEMA or len(graph.get("nodes", [])) != 5 or graph.get("output") != 4:
        raise ValueError("Expected three bound quantities and two binary operations.")
    powers = []
    for index, node in enumerate(graph["nodes"]):
        op, refs = node["op"], node["inputs"]
        if op in ROLES and not refs:
            signature = tuple(int(op == name) for name in ROLES)
        elif op in ("multiply", "divide") and len(refs) == 2:
            if any(type(ref) is not int or not 0 <= ref < index for ref in refs):
                raise ValueError("Invalid operand order.")
            a, b = (powers[ref] for ref in refs)
            if op == "divide" and b[2]:
                raise ValueError("The expression is undefined at zero share.")
            sign = 1 if op == "multiply" else -1
            signature = tuple(i + sign*j for i, j in zip(a, b))
        else:
            raise ValueError("Invalid quantity node.")
        powers.append(signature)
    if powers[-1] != (1, -1, 1):
        raise ValueError("The expression has the wrong dependence on the measured quantities.")


def evaluate(graph, binding):
    _prove(graph)
    inputs = binding.inputs
    values, events = [], []
    for index, node in enumerate(graph["nodes"]):
        op, refs = node["op"], node["inputs"]
        arguments = [values[ref] for ref in refs]
        value = Fraction(inputs[op]) if op in ROLES else FUNCTION[op](*arguments)
        values.append(value)
        events.append({"node": index, "operation": op, "operand_nodes": list(refs),
                       "input_value": [str(x) for x in arguments], "output_value": str(value)})
    return values[-1], events


def _oracle(binding):
    """Independent definition: selected measure divided by the measure in one unit."""
    total, amount, share = (Fraction(binding.inputs[k]) for k in ROLES)
    if total <= 0 or amount <= 0 or not 0 <= share <= 1:
        raise ValueError("Measurements must be positive and share must be in [0, 1].")
    return (share * total) / amount


def _complete(receipt):
    if (receipt.get("route") not in ("inkling", "teacher") or not receipt.get("id")
            or receipt.get("finish_reason") != "eos" or not valid_meter(receipt)
            or not (receipt.get("answer") or "").strip()):
        raise ValueError("A completed metered teacher answer is required for this lesson.")


def _visible_claim(answer, unit, expected, *, full_count=None):
    """Read an explicit result claim. Intermediate whole counts are not answers."""
    singular, plural = unit_forms(unit)
    names = "(?:" + "|".join(re.escape(s) for s in sorted({singular, plural}, key=len, reverse=True)) + ")"
    number = r"(?<![\d.,/−-])(?P<value>\d{1,14}(?:\.\d{1,8}|/\d{1,8})?)"
    measure = number + r"\s+" + names + r"\b"
    cleaned = answer.replace("**", "").replace("__", "").replace("’", "'").strip()
    cleaned = re.sub(r"(?<![0-9,])[0-9]{1,3}(?:,[0-9]{3})+(?![0-9,])",
                     lambda match: match[0].replace(",", ""), cleaned)
    uncertain = r"\b(?:no|not|never|maybe|might|could|either|or|about|roughly|approximately|between|at least|at most)\b"
    # A different count may be an intermediate equal to the whole-unit count.
    # Verify its preceding division before allowing it inside a worked answer.
    for number_unit in re.finditer(measure, cleaned, re.I):
        try:
            stated = Fraction(number_unit["value"])
        except ZeroDivisionError as exc:
            raise ValueError("Teacher supplied an undefined count.") from exc
        if stated != expected:
            division = re.search(r"(\d+)\s*(?:/|÷)\s*([1-9]\d*)\s*=\s*$", cleaned[:number_unit.start()])
            left = re.split(r"[.;!?\n]", cleaned[:number_unit.start()])[-1].strip()
            right = re.split(r"[.;!?\n]", cleaned[number_unit.end():])[0].strip()
            marked_total = (left.lower() in ("", "there are", "there were") and
                            right.lower() in ("total", "in total", "altogether"))
            backed_by_division = division and Fraction(int(division[1]), int(division[2])) == stated
            if stated != full_count or not (marked_total or backed_by_division):
                raise ValueError("An additional count is unsupported by the whole-unit arithmetic.")
    action = r"(?:ate|eats?|consumed|used|took|selected|chose|received|bought|got|drank|served)"
    head = rf"(?:\b{action}\s+(?:(?:a total of|exactly|only)\s+)?|(?:\b(?:final\s+)?(?:answer|result)\s*(?:is\s+|[:=]\s*)))"
    for statement in re.split(r"\.(?=\s|$)|[!?;\n]", cleaned):
        if re.search(measure, statement, re.I) and (
                re.search(uncertain, statement, re.I) or "n't " in statement.lower()):
            raise ValueError("A qualified or alternative count cannot verify an exact result.")
    claims = []
    for m in re.finditer(head + number + r"(?:\s+(?P<unit>[a-z]+))?", cleaned, re.I):
        tail = cleaned[m.end():].lstrip()
        if tail.startswith(("%", "/", "*", "×", "÷")) or (m["unit"] or "").lower() in {"percent", "of"}:
            continue  # Restating a share or an intermediate expression.
        if m["unit"] and not re.fullmatch(names, m["unit"], re.I):
            raise ValueError("A stated count uses a different unit.")
        claims.append(m.group("value"))
    # Also accept a stand-alone answer line (including an item scope).
    line = r"(?:^\s*|\n\s*)" + measure + r"(?:\s+of\s+[\w -]+)?[.!]?\s*(?:$|\n)"
    claims.extend(m.group("value") for m in re.finditer(line, cleaned, re.I | re.M))
    if not claims:
        bare = re.fullmatch(number + r"\.?", cleaned)
        if bare:
            claims = [bare.group("value")]
    try:
        amounts = {Fraction(v) for v in claims}
    except ZeroDivisionError as exc:
        raise ValueError("Teacher supplied a zero denominator in its result.") from exc
    if amounts != {expected}:
        raise ValueError("A unique visible count agreeing with the bound quantity is required.")


def _observation(receipt):
    return {k: receipt[k] for k in ("id", "answer", "finish_reason", "route", "teacher_adapter",
            "teacher_identity", "model", "prompt_rows", "decode_rows", "usage", "elapsed_ms") if k in receipt}


def qualify(store, prompt, binding, primary, *, teacher=None, observe=None):
    """Compile actual teacher output; persist only after independent semantic and changed-input checks."""
    from moc_part_quantity import PART_QUANTITY_CONTRACT, inspect_binding

    if inspect_binding(prompt) != binding or (primary.get("prompt") and primary["prompt"] != prompt):
        raise ValueError("The source prompt and quantity binding do not match.")
    _complete(primary)
    expected = _oracle(binding)
    _visible_claim(primary["answer"], binding.unit, expected, full_count=binding.whole / binding.per_unit)
    receipts = []
    teacher = teacher or request_teacher
    primary_provider = primary.get("teacher_adapter") or ("native" if primary["route"] == "inkling" else None)
    if not primary_provider:
        raise ValueError("The primary teacher provider is unknown.")

    def ask(system, user, schema, budget=256):
        receipt = teacher([{"role": "system", "content": system}, {"role": "user", "content": user}],
                          max_tokens=budget, response_schema=schema)
        observation = _observation(receipt)
        observation["challenge_sha256"] = sha256(json.dumps(
            [system, user, schema, budget], sort_keys=True, separators=(",",":")).encode()).hexdigest()
        receipts.append(observation)
        if observe:
            observe(observation)
        _complete(receipt)
        if receipt.get("teacher_adapter") != primary_provider:
            raise ValueError("The connected teacher changed during the lesson.")
        if primary.get("teacher_identity") and primary["teacher_identity"] != receipt.get("teacher_identity"):
            raise ValueError("The connected teacher identity changed during the lesson.")
        if receipt["id"] in {primary["id"], *(r["id"] for r in receipts[:-1])}:
            raise ValueError("Qualification requires independent teacher call IDs.")
        return receipt["structured"]

    scope_evidence = None
    if binding.scope:
        scope_evidence = _teach_scope(binding, primary, ask)
    example = {"user_question": prompt, "your_visible_answer": primary["answer"],
               "bound_inputs": {name: str(binding.inputs[name]) for name in ROLES}}
    proposed = ask(
        "Teach a reusable arithmetic expression for the count asked for in the question. "
        "The input whole is the total measured quantity. per_unit is the measure in one countable unit. "
        "share is already a fraction from zero to one. Use these three symbolic names once each, "
        "parentheses and * or /. Return the expression in the required JSON object. "
        "Use no example values, constants or equation sign.", json.dumps(example), PROPOSAL)
    expression = proposed["expression"]
    graph = expression_graph(expression)
    value, _ = evaluate(graph, binding)
    if value != expected:
        raise ValueError("The compiled graph disagreed with the teacher case.")
    contrasts = []
    used_repair = False
    for index, (total, amount, share) in enumerate((*WITNESSES, REPAIR_WITNESS)):
        question = binding.changed_prompt(total, amount, share)
        counter = inspect_binding(question)
        if (counter is None or (counter.scope.model_fields() if counter.scope else None) !=
                (binding.scope.model_fields() if binding.scope else None)):
            raise ValueError("A changed example did not preserve the grounded referent.")
        if tuple(counter.inputs[name] for name in ROLES) != (total, amount, share):
            raise ValueError("Counterfactual wording failed to bind all changed inputs.")
        witness = ask("Solve the user's complete word problem. First write a short arithmetic statement for "
                      "the selected portion and finish it with an equals sign and the final result. Then report "
                      "how many units the named person took, ate, drank or used in selected_units, and the "
                      "requested count noun in unit. An intermediate total describes the entire group.",
                      question, WORKED_COUNT, budget=768)
        actual = witness["selected_units"]
        verified_unit = witness["unit"].strip().casefold() in unit_forms(counter.unit)
        computed, _ = evaluate(graph, counter)
        oracle = _oracle(counter)
        if computed != oracle:
            raise ValueError("The compiled graph disagrees with the independent quantity verifier.")
        row = {"prompt":question, "inputs":{k:str(v) for k,v in counter.inputs.items()},
               "output":str(computed), "first_answer":witness, "teacher_request_id":receipts[-1]["id"]}
        if (type(actual) is not int or actual != oracle or not verified_unit
                or not _verified_work(witness["arithmetic"], counter, oracle)):
            if used_repair or index == len(WITNESSES):
                raise ValueError("A further changed-input teacher answer failed arithmetic validation.")
            used_repair = True
            repaired = ask("Solve the word problem from its supplied facts. Give two separate counts: "
                           "how many counted units make up the entire measured group, and how many "
                           "counted units make up the portion the question asks for. Use the JSON fields.",
                           question, TWO_COUNTS)
            if (type(repaired.get("total_units")) is not int or repaired["total_units"] != counter.whole / counter.per_unit
                    or type(repaired.get("selected_units")) is not int or repaired["selected_units"] != oracle):
                raise ValueError("The independent whole and selected counts did not both validate on repair.")
            row.update(first_answer_verified=False, repair_answer=repaired, repair_request_id=receipts[-1]["id"])
        else:
            row["first_answer_verified"] = True
        contrasts.append(row)
    evidence = {"source": "teacher-proposed role expression", "teacher_request_id": primary["id"],
                "teacher_adapter": primary_provider, "source_prompt": prompt,
                "teacher_answer_sha256": sha256(primary["answer"].encode()).hexdigest(),
                "teacher_equation": expression, "source_result": str(value), "proof": "Exact exponents [1,-1,1] over the bound domain including zero share",
                "changed_inputs": contrasts, "teacher_observations": receipts}
    if not numeric_receipt_qualified(evidence):
        raise ValueError("The qualification receipt is incomplete.")
    signature = contract_id(PART_QUANTITY_CONTRACT)
    status = "confirmed"
    previous = store.lookup_execution(PART_QUANTITY_CONTRACT)
    if previous is None:
        program = [n["op"] for n in graph["nodes"]]
        try:
            saved = store.admit(PART_QUANTITY_CONTRACT, program, evidence, graph=graph)
        except ValueError:
            # Another worker may have committed an equivalent operand ordering.
            previous = store.lookup_execution(PART_QUANTITY_CONTRACT)
            if previous is None:
                raise
        else:
            status = "admitted" if saved.get("teacher_request_id") == primary["id"] else "confirmed"
            previous = {"numeric_qualified": True, "graph": graph}
    if not previous.get("numeric_qualified"):
        raise ValueError("Existing quantity record lacks a qualified numerical receipt.")
    evaluate(previous["graph"], binding)
    result = {"graph": previous["graph"], "contract_id": signature, "evidence": evidence,
              "teacher_calls": receipts, "admission": status}
    if scope_evidence is not None:
        contract = binding.scope.contract()
        # Publish the relation last. A failed check or missing executable graph
        # cannot enable the new interpretation on the live request path.
        scope_evidence.update(teacher_request_id=primary["id"], teacher_adapter=primary_provider,
                              teacher_answer_sha256=evidence["teacher_answer_sha256"],
                              qualification=evidence, target_contract=signature)
        saved = store.admit(contract, ["resolve_selected_whole"], scope_evidence)
        result.update(scope_id=contract_id(contract), scope_evidence=scope_evidence)
        if saved.get("teacher_request_id") == primary["id"]:
            result["admission"] = "admitted"
    return result



def _teach_scope(binding, primary, ask):
    """Ground the teacher's referent proposal to independent source roles, then change only the referent."""
    from moc_part_quantity import inspect_binding

    scope = binding.scope
    fields = {
        "container": {"type": "string", "maxLength": 35},
        "contents": {"type": "string", "maxLength": 35},
        "count_unit": {"type": "string", "maxLength": 35},
        "reference": {"type":"string", "enum":["container", "contents", "unresolved"]},
    }
    schema = {"type":"object", "additionalProperties":False, "required":list(fields), "properties":fields}
    proposed = ask(
        "Identify the measured grouping, its contents, and the one counted unit in this word problem. "
        "Use one noun from the problem for each. For reference, say whether the fraction explicitly "
        "names the container or its contents. Say unresolved if the measured thing is not a grouping "
        "of the counted units, including depictions, ownership, or unrelated things. Containers include "
        "an ordered quantity of goods or a measured supply of material. Return the required JSON.",
        binding.source, schema)
    roles = {k: unit_forms(str(proposed[k]).strip().lower())[0] for k in ("container", "contents", "count_unit")}
    roles["reference"] = proposed["reference"]
    repair = None
    if roles != scope.model_fields():
        repair = _repair_scope(binding, proposed, ask)
    start, end = scope.reference_span
    contrast = binding.source[:start] + "a separate unmeasured item" + binding.source[end:]
    if inspect_binding(contrast) is not None:
        raise ValueError("Changing only the referent should invalidate this calculation.")
    determination = {"type":"object", "additionalProperties":False, "required":["determined"],
                     "properties":{"determined":{"type":"boolean"}}}
    answer = ask("Decide if the exact count the user asks for is determined by the supplied facts alone. "
                 "Different items may have different quantities. Return determined true or false.",
                 contrast, determination)
    if answer.get("determined") is not False:
        raise ValueError("The teacher allowed an unrelated referent in the changed-scope control.")
    return {"source": "teacher-grounded quantity reference", "proposal": proposed,
            "source_prompt": binding.source, "reference_span": [start, end],
            "negative_prompt": contrast, "negative_response": answer, "repair": repair}



def _repair_scope(binding, first, ask):
    """Locate the reference and test its dependency on the supplied whole, one claim per call."""
    from moc_part_quantity import inspect_binding

    scope = binding.scope
    start, end = scope.reference_span
    source_ref = binding.source[start:end]
    whole_start, whole_end = scope.whole_span
    unit_start, unit_end = scope.unit_span
    phrase = binding.source[whole_start:whole_end]
    requested = binding.source[unit_start:unit_end]
    # Grammar already identified these candidates. Inkling resolves the
    # fraction in the original source, including an unbound option.
    ref_options = [scope.contents, "UNRESOLVED", scope.container]
    choice = lambda name, options: {"type":"object", "required":[name],"additionalProperties":False,
                                    "properties":{name:{"type":"string","enum":options}}}
    word = ask("Read the selected-fraction statement in the user's original problem. Which of the "
               "offered nouns does the fraction explicitly name? Select UNRESOLVED if it names "
               "neither, several or an unidentified object. Match grammatical number as needed.",
               json.dumps({"original":binding.source, "selected_phrase": source_ref}),
               choice("noun", ref_options))
    selected = scope.container if scope.reference == "container" else scope.contents
    if word["noun"] != selected:
        raise ValueError("The teacher could not locate the selected noun in the original statement.")
    # A second whole of the same kind can have a different amount. Only change
    # which whole was used. The nouns, both measured values, count unit and
    # fraction remain present. Keeping the noun rules out a lexical-only pass.
    _, ref_noun = source_ref.rsplit(" ", 1) if " " in source_ref else ("",source_ref)
    contrast = binding.source[:start] + "a different unmeasured " + ref_noun + binding.source[end:]
    if inspect_binding(contrast) is not None:
        raise ValueError("A separate unmeasured whole still bound to the measured group.")
    whole_value = str(binding.whole)
    part_value = str(binding.per_unit)
    if whole_value == part_value:
        raise ValueError("Equal candidate values cannot distinguish the whole measurement from its unit.")
    question = ("For the particular group whose fraction the person takes, eats, drinks or uses, "
                "which supplied number is its ENTIRE measured amount before taking that fraction? "
                "Choose UNKNOWN if this group's total is missing. A number per counted unit alone "
                "cannot supply that total. The whole measured elsewhere might belong to a different group.")
    decisions = []
    for prompt, options, expected in ((binding.source, [part_value,"UNKNOWN",whole_value],whole_value),
                                      (contrast, [whole_value,part_value,"UNKNOWN"],"UNKNOWN")):
        decision = ask(question, prompt, choice("whole_measure", options))
        decisions.append({"prompt":prompt,"options":options,"decision":decision})
        if decision["whole_measure"] != expected:
            raise ValueError("The teacher could not distinguish the measured source from a different whole.")
    return {"first_proposal":first, "grounded_spans":{"measured_group":list(scope.whole_span),
            "share_reference":list(scope.reference_span),"requested_unit":list(scope.unit_span)},
            "measured_group":phrase,"requested_unit":requested, "selected_phrase":source_ref,
            "teacher_selected": word, "source_measure_decisions":decisions}



def _verified_work(work, frame, expected):
    """Check a bounded numeric expression against exact values and source-operand provenance.

    Each exponent identifies whole, measure per unit, share numerator, or share
    denominator. Intermediate whole counts may be used after a verified equation
    derives them. Equal numeric literals alone cannot manufacture a missing role.
    """
    if not isinstance(work, str) or not 0 < len(work) <= 320:
        return False
    # Keep possible roles by numeric value. Two source roles can coincide.
    from collections import defaultdict
    symbols = defaultdict(set)
    target = (1,-1,1,-1)
    for val, powers in ((frame.whole,(1,0,0,0)),(frame.per_unit,(0,1,0,0)),
                        (frame.share.numerator,(0,0,1,0)),(frame.share.denominator,(0,0,0,1)),
                        (frame.share,(0,0,1,-1))):
        symbols[Fraction(val)].add(powers)
    def parse(node, source):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            spelling = ast.get_source_segment(source, node)
            if spelling and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", spelling):
                value = Fraction(spelling)
                return value,symbols.get(value, set())
        if isinstance(node,ast.BinOp) and type(node.op) in (ast.Mult,ast.Div):
            x,a = parse(node.left,source)
            y,b = parse(node.right,source)
            direction = 1 if type(node.op) is ast.Mult else -1
            # Positive inputs make a denominator of zero, or repeating a role,
            # inadmissible even if a particular example happens to cancel out.
            val = x*y if direction == 1 else x/y
            paths = {tuple(u+direction*v for u,v in zip(left,right)) for left in a for right in b
                     if not any(u and v for u,v in zip(left,right))}
            return val,paths
        raise ValueError("Only source operands, multiplication and division are supported.")
    work = re.sub(r"(?<![0-9,])[0-9]{1,3}(?:,[0-9]{3})+(?![0-9,])",
                  lambda m:m[0].replace(",",""),work).replace("÷","/").replace("×","*")
    lines = [line.strip().rstrip(".").strip() for line in re.split(r"[;\n]",work) if line.strip()]
    if not 1 <= len(lines) <= 6:
        return False
    units = "|".join(re.escape(u) for u in set(unit_forms(frame.unit)))
    try:
        for line in lines:
            lhs, equals, rhs = line.partition("=")
            src = lhs.strip()
            tree = ast.parse(src, mode="eval")
            if len(list(ast.walk(tree))) > 48 or not isinstance(tree.body, ast.BinOp):
                return False
            val, paths = parse(tree.body, src)
            if not paths:
                return False
            if equals:
                rhs = re.fullmatch(rf"\s*(\d+(?:\.\d+)?)(?:\s+(?:{units}))?\s*", rhs, re.I)
                if not rhs or Fraction(rhs[1]) != val:
                    return False
            symbols[val].update(paths)
        return val == expected and target in paths
    except (SyntaxError, ValueError, ZeroDivisionError, RecursionError):
        return False
