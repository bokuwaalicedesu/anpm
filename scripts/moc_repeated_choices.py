"""Teach and execute an ordered product of independent, identical finite choice sets."""

from dataclasses import dataclass
from hashlib import sha256
from itertools import product
from math import comb, perm
import re

from moc_context_links import contract_id

CONTRACT = {"domain": "basic_math", "operation": "count_ordered_independent_choices",
            "policy": "nonempty-positions-with-replacement-v1"}
SIGNATURES = {
    "choices_per_position": ((), "Count"),
    "ordered_position_count": ((), "Count"),
    "integer_power": (("Count", "Count"), "Count"),
}
WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()
NUMBER = r"(?:[0-9]{1,2}|" + "|".join(WORDS) + ")"
SYMBOL = r"(?:colou?rs?|symbols?|letters?|digits?|choices?|options?|characters?)"
PLACE = r"(?:positions?|slots?|places?)"
CHOICE_DIM = re.compile(rf"\b({NUMBER})\s+(?:(?:different|distinct|available|possible)\s+)?{SYMBOL}\b")
PLACE_DIM = re.compile(rf"\b({NUMBER})[ -]+(?:(?:ordered|labeled|labelled|numbered)\s+)?{PLACE}\b")
OBJECT = r"(?:(?:possible|secret|distinct|different|ordered|access|valid)\s+)*(?:codes?|sequences?|arrangements?|strings?|patterns?|configurations?|passwords?)"
TARGET = re.compile(rf"how many (?:{OBJECT})(?:(?: are (?:there|possible)| can (?:be (?:formed|made)|you (?:form|make))))?")
FILL = re.compile(rf"(?:no {PLACE} (?:can|may) be (?:left )?(?:empty|blank)|(?:each|every|all(?: the)?) {PLACE} (?:is|are|must be|has to be) (?:filled|occupied)|(?:each|every) {PLACE} (?:uses|holds|contains) (?:one|a single) {SYMBOL})")
REPEAT = re.compile(rf"(?:(?:(?:a|the|each) )?{SYMBOL} (?:can|may) (?:be (?:repeated|reused)|repeat)|repetitions? (?:is|are) (?:allowed|permitted)|(?:with replacement|repeats allowed))")
# Parse entire clauses. Qualifiers or extra requests that the grammar cannot
# bind must defer, even when the original words for both dimensions are present.
LEAD = rf"(?:(?:an?|the) )?(?:{OBJECT}|row|board|lock)"
DIM_STMT = (
    rf"(?:{LEAD} (?:has|uses|contains|provides) |there are |for (?:an?|the) row of )?(?:@slots|@choices)(?: per (?:slot|position))?",
    rf"(?:{LEAD} (?:has|uses|contains|provides) )?(?:@choices|@slots) and (?:has |uses )?(?:@choices|@slots)(?: per (?:slot|position))?",
    rf"(?:{OBJECT}) are (?:formed|made) by (?:placing|putting) (?:pegs|pieces|tokens) of @choices (?:in|into) @slots",
    rf"(?:{LEAD} (?:has|uses) )?@slots (?:using|with|from) @choices",
    rf"(?:an? )?@slots (?:{OBJECT}) (?:uses|has|can use) @choices",
)
DIM_STMT = tuple(re.compile(x) for x in DIM_STMT)
PER_SLOT_OPTIONS = re.compile(rf"(?:each|every) {PLACE} (?:has|offers) @choices")
PER_SLOT_VALUE = re.compile(rf"(?:each|every) {PLACE} (?:uses|takes|holds|must (?:contain|hold)|is filled with)"
                            r" (?:one|any one) of (?:the )?@choices")

@dataclass(frozen=True)
class Dimensions:
    choices: int
    slots: int

    def __post_init__(self):
        if type(self.choices) is not int or type(self.slots) is not int or not (1 <= self.choices <= 32 and 1 <= self.slots <= 16):
            raise ValueError("Counting requires 1–32 choices and 1–16 positions.")


def _number(value):
    return int(value) if value.isdigit() else WORDS.index(value)


def bind(prompt):
    if not isinstance(prompt, str) or len(prompt) > 600:
        return None
    text = " ".join(prompt.lower().strip().split())
    # The game name is incidental to the explicit rules that follow.
    text = re.sub(r"^in (?:the|a) game (?:of|called) [a-z][a-z0-9-]{0,24},\s*", "", text)
    pieces = [x.strip() for x in re.split(r"[.!?;,]+|\s+and\s+(?=(?:no |all |each |every |the [a-z]+ may ))", text) if x.strip()]
    if len(pieces) < 2 or not TARGET.fullmatch(pieces[-1]):
        return None
    dims = {"choices": [], "slots": []}
    repeat = filled = False
    choice_kinds = set()
    repeated_kinds = set()
    filled_kinds = set()

    def symbol_kinds(clause):
        return {word.removesuffix("s").replace("colour","color") for word in re.findall(r"\b" + SYMBOL + r"\b",clause)}
    for clause in pieces[:-1]:
        clause = clause.removeprefix("and ")
        if FILL.fullmatch(clause):
            filled_kinds.update(symbol_kinds(clause))
            filled = True
            continue
        if REPEAT.fullmatch(clause):
            repeated_kinds.update(symbol_kinds(clause))
            repeat = True
            continue
        for name, pattern in (("choices", CHOICE_DIM), ("slots", PLACE_DIM)):
            def sub(match):
                dims[name].append(_number(match[1]))
                if name == "choices":
                    choice_kinds.update(symbol_kinds(match[0]))
                return "@" + name
            clause = pattern.sub(sub, clause)
        if PER_SLOT_VALUE.fullmatch(clause):
            # One occupant selected from an allowed palette fills the position.
            filled = True
        elif PER_SLOT_OPTIONS.fullmatch(clause):
            # A list of available alternatives alone does not require occupancy.
            # Physical supplies (e.g. "each slot has four marbles") are not alternatives.
            if not choice_kinds.issubset({"choice", "option"}):
                return None
        elif not any(pattern.fullmatch(clause) for pattern in DIM_STMT):
            return None
    if not (repeated_kinds | filled_kinds).issubset(choice_kinds):
        return None
    if not repeat or not filled or any(len(v) != 1 for v in dims.values()):
        return None
    choices, slots = dims["choices"][0], dims["slots"][0]
    if 1 <= choices <= 32 and 1 <= slots <= 16:
        return Dimensions(choices, slots)
    return None


HYPOTHESES = {
    "choices ** slots": pow,
    "slots ** choices": lambda c, s: s ** c,
    "choices * slots": lambda c, s: c * s,
    "ordered without replacement": lambda c, s: perm(c,s) if c >= s else 0,
    "unordered with replacement": lambda c,s: comb(c+s-1,s),
    "unordered without replacement": lambda c,s: comb(c,s) if c >= s else 0,
}


def graph():
    return {"schema":"anpm.grounded-dag.v1", "nodes":[
        {"op":"choices_per_position","inputs":[]},
        {"op":"ordered_position_count","inputs":[]},
        {"op":"integer_power","inputs":[0,1]}], "output":2}


def execute(record, dims, stage=None):
    if record != graph():
        raise ValueError("The choices program has unknown operations or operand order.")
    values = []
    for i, node in enumerate(record["nodes"]):
        inputs = [values[j] for j in node["inputs"]]
        if node["op"] == "choices_per_position":
            value = dims.choices
        elif node["op"] == "ordered_position_count":
            value = dims.slots
        else:
            value = pow(*inputs)
        values.append(value)
        if stage:
            stage(f"choice_node_{i}", node["op"], "ok", dict(
                node=i,operation=node["op"],operand_nodes=node["inputs"],input_value=inputs,output_value=value))
    return values[record["output"]]


def handle(prompt, store, run, stage, admission):
    if (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_induced import lib as _ind_lib, raise_induced, take_optional_json
        out = _C.c_void_p()
        rc = _ind_lib().anpm_repeated_choices_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc < 0:
            raise_induced(ValueError)
        data = take_optional_json(out)
        if rc == 1 and data is not None:
            if "router_binding" in data:
                run["router_binding"] = data["router_binding"]
            admitted_emitted = False
            for st in data.get("stages", ()):
                sk = st.get("key") or st.get("name")
                if sk == "admission":
                    det = st.get("details", {})
                    admission(det.get("kind", "hit"), st.get("label", ""), st.get("status", "ok"),
                              contract=det.get("contract", CONTRACT),
                              receipt_contract_id=det.get("receipt_contract_id", data["contract_id"]))
                    admitted_emitted = True
                else:
                    if not admitted_emitted and sk == "choice_node_0":
                        admission("hit", "Load the qualified finite-choice graph", "ok",
                                  contract=CONTRACT, receipt_contract_id=data["contract_id"])
                        admitted_emitted = True
                    stage(sk, st["label"], st["status"], st.get("details", {}))
            if not admitted_emitted:
                admission("hit", "Load the qualified finite-choice graph", "ok",
                          contract=CONTRACT, receipt_contract_id=data["contract_id"])
            run.update(
                route="moc",
                accepted=True,
                answer=str(data["answer"]),
                variant="ordered_independent_choices",
                bindings=data["bindings"],
                program=data["program"],
                compiled_graph=data["compiled_graph"],
                contract_id=data["contract_id"],
            )
            return True
        if data is not None and "choice_role_veto" in data:
            run["choice_role_veto"] = data["choice_role_veto"]
            stage("choice_role_guard", "Check the learned wording guard", "deferred", data["choice_role_veto"])
            return False
        # Unmatched by C++ repeated choices; still check count_scope nomination if present
        from moc_count_scope import inspect_scope
        resolved = inspect_scope(store, prompt)
        if resolved is None:
            return False
        if resolved[0] is None:
            run["count_scope_nomination"] = resolved[1]
            stage("count_scope_nomination", "Suggest a counting lesson for the teacher", "observed", resolved[1])
            return False
        dims, learned = resolved
        record = store.lookup_execution(CONTRACT)
        if not record or not record.get("numeric_qualified") or record.get("graph") != graph():
            return False
        if learned:
            run["router_binding"] = learned
            stage("learned_choice_roles", "Teacher-verified wording · choices and slots", "ok", learned)
        bindings = {"choices": dims.choices, "slots": dims.slots, "repetition": True, "ordered": True, "empty_slots": False}
        stage("bind", "Bind ordered, filled positions and repeatable choices", "ok", bindings)
        identity = contract_id(CONTRACT)
        admission("hit", "Load the qualified finite-choice graph", "ok", contract=CONTRACT, receipt_contract_id=identity)
        total = execute(record["graph"], dims, stage)
        run.update(route="moc", accepted=True, answer=str(total), variant="ordered_independent_choices",
                   bindings=bindings, program=record["program"], compiled_graph=record["graph"], contract_id=identity)
        stage("finish", "Return the number of possible ordered outcomes", "ok", {"answer": str(total)})
        return True
    from moc_choice_role_forms import resolve_form
    resolved = resolve_form(store, prompt)
    learned = None
    if resolved is not None:
        dims, learned = resolved
        if dims is None:
            run["choice_role_veto"] = learned
            stage("choice_role_guard", "Check the learned wording guard", "deferred", learned)
            return False
    else:
        dims = bind(prompt)
        if dims is None:
            from moc_choice_clauses import bind_family
            resolved = bind_family(store, prompt)
            if resolved is None:
                from moc_count_scope import inspect_scope
                resolved = inspect_scope(store,prompt)
                if resolved is not None and resolved[0] is None:
                    run["count_scope_nomination"]=resolved[1]
                    stage("count_scope_nomination","Suggest a counting lesson for the teacher","observed",resolved[1])
                    return False
            if resolved is None:
                return False
            dims, learned = resolved
    record = store.lookup_execution(CONTRACT)
    if not record or not record.get("numeric_qualified") or record.get("graph") != graph():
        return False
    if learned:
        run["router_binding"] = learned
        stage("learned_choice_roles", "Teacher-verified wording · choices and slots", "ok", learned)
    bindings = {"choices":dims.choices,"slots":dims.slots,"repetition":True,"ordered":True,"empty_slots":False}
    stage("bind","Bind ordered, filled positions and repeatable choices","ok",bindings)
    identity = contract_id(CONTRACT)
    admission("hit","Load the qualified finite-choice graph","ok",contract=CONTRACT,receipt_contract_id=identity)
    total = execute(record["graph"],dims,stage)
    run.update(route="moc",accepted=True,answer=str(total),variant="ordered_independent_choices",
               bindings=bindings,program=record["program"],compiled_graph=record["graph"],contract_id=identity)
    stage("finish","Return the number of possible ordered outcomes","ok",{"answer":str(total)})
    return True


def conclusion(answer):
    if len(answer) > 10000 or re.search(r"\b(?:maybe|approximately|assuming|instead|unclear|whether|might)\b",answer,re.I):
        return None
    text = answer.replace("**","").replace("$","").replace(r"\,","").replace(r"\!","")
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"\\(?:boxed|text|mathrm)\{([^{}]+)\}",r"\1",text)
    text = re.sub(r"\\[\[\]()]", "",text)
    integer = r"(?<![\d.\-])([0-9]{1,30})(?![\d.](?=\d))"
    # Require an explicit numerical conclusion. Intermediate products may have
    # different values, but explicitly labelled answers must agree.
    claim = rf"(?:answer|result|total|number of (?:possible )?{OBJECT})"
    # Read labels at their starting position. A newline after a bare integer
    # terminates that claim, even when the next line begins with more prose.
    # A labelled calculation may start with an operand (e.g. "3 × 3 = 9").
    numeric = r"([+-]?[0-9]+(?:\.[0-9]+)?)"
    operator = re.compile(r"[ \t]*(?:[*/^×+÷−-]|\\(?:times|cdot|div)\b|times\b)", re.I)
    labels = []
    for match in re.finditer(r"\b"+claim+r"\s*(?:is\b|[:=])\s*"+numeric,text,re.I):
        literal = match[1]
        remainder = text[match.end():].split("\n",1)[0]
        if operator.match(remainder):
            equalities = list(re.finditer(r"=\s*"+numeric,remainder))
            if not equalities or operator.match(remainder[equalities[-1].end():]):
                return None
            literal = equalities[-1][1]
        if not re.fullmatch(r"[+]?\d{1,30}(?:\.0+)?", literal):
            return None
        labels.append(int(literal.split(".")[0]))
    ending = re.search(r"(?:^|[=:]\s*|\b(?:are|is|yields|gives)\s+)"+integer+
                       rf"(?:\s+(?:possible\s+)?(?:{OBJECT}|ways|outcomes))?[.!]?\s*$",text,re.I)
    if not ending:
        return None
    value = int(ending[1])
    if any(v != value for v in labels):
        return None
    return value


def qualify(item,store,guess):
    from moc_scalar_relation import worked_probe, independent_receipt
    dims = bind(item["prompt"])
    if dims is None or item.get("image_present"):
        return None
    observations = []
    selection = {"vocabulary":list(HYPOTHESES),"survivors":[],"chosen_before_confirmation":None}
    decision = {"proposed_domain":guess,"rules":[],"quantity_probes":observations,"choice_selection":selection}
    def withheld(reason):
        return {**decision,"decision":"withheld","reason":reason}
    source = conclusion(item.get("teacher_answer",""))
    candidates = [name for name, fn in HYPOTHESES.items() if source == fn(dims.choices,dims.slots)]
    selection["survivors"].append(len(candidates))
    if not candidates:
        return withheld("The original answer did not establish an eligible count.")
    # A source collision never serves as its own numerical teaching probe.
    pool = [(3,2),(2,4),(4,3),(5,2)]
    probes = [p for p in pool if p != (dims.choices,dims.slots)][:3]
    for idx,(c,s) in enumerate(probes):
        if idx == 2:
            if candidates != ["choices ** slots"]:
                return withheld("The observed counts do not uniquely select the verified ordered product.")
            selection["chosen_before_confirmation"] = candidates[0]
        prompt = (f"A code has {s} positions and {c} symbols. Symbols can repeat. "
                  "Every position must be filled. How many codes are possible?")
        witness = worked_probe(prompt,"number")
        verified = independent_receipt(witness,item,observations)
        observations.append(witness)
        observed = conclusion(witness.get("answer",""))
        oracle = sum(1 for _ in product(range(c),repeat=s))
        if not verified or observed != oracle:
            return withheld("A changed answer failed independent enumeration or lacked complete teacher evidence.")
        if idx < 2:
            candidates = [name for name in candidates if HYPOTHESES[name](c,s)==observed]
            selection["survivors"].append(len(candidates))
        elif execute(graph(),Dimensions(c,s)) != observed:
            return withheld("The reserved confirmation disagreed with the selected graph.")
    evidence = dict(teacher_request_id=item["teacher_id"],teacher_adapter=item.get("teacher_adapter"),
                    teacher_answer_sha256=sha256(item["teacher_answer"].encode()).hexdigest(),
                    teacher_equation=selection["chosen_before_confirmation"],review_id=item["id"],
                    proof="Enumerated ordered Cartesian products on changed inputs.",changed_inputs=observations,induction=selection)
    prior = store.lookup_execution(CONTRACT)
    packed = graph()
    store.admit(CONTRACT,[n["op"] for n in packed["nodes"]],evidence,graph=packed)
    if not prior:
        from moc_choice_clauses import enqueue_seed
        decision["clause_followup"] = enqueue_seed(store.path, item)
    return {**decision,"decision":"verified" if prior else "admitted","contract_id":contract_id(CONTRACT),
            "reason":"Unique ordered-product program confirmed by an additional independently solved example."}
