"""Qualify a teacher-selected scalar graph for a real Euclidean self dot product."""
from fractions import Fraction
from hashlib import sha256
import re

from moc_context_links import contract_id
from moc_teacher_graph import execute, pack
from moc_temperature import display


CONTRACT = {"domain": "basic_math", "operation": "euclidean_self_dot", "policy": "scalar-relation-v1"}
NUMBER = r"(?:0|[1-9]\d{0,8})(?:\.\d{1,6})?"
SYMBOL = r"[A-Za-z]"
SEPARATOR = r"(?:\s*[,;.]\s*|\s+then\s+)"
# Every accepted utterance must bind the same symbol on the norm and both sides
# of the product. Full matching also rejects different metrics or extra tasks.
SOURCES = (
    rf"(?:if\s+|given\s+)?‖\s*(?P<var>{SYMBOL})\s*‖\s*=\s*(?P<n>{NUMBER})",
    rf"(?:a\s+)?(?:real\s+)?vector\s+(?P<var>{SYMBOL})\s+has\s+(?:an?\s+)?(?:euclidean\s+)?"
    rf"(?:length|norm|magnitude)(?:\s+of)?\s+(?P<n>{NUMBER})",
    rf"(?:the\s+)?(?:euclidean\s+)?(?:norm|length|magnitude)\s+of\s+(?:vector\s+)?"
    rf"(?P<var>{SYMBOL})\s+is\s+(?P<n>{NUMBER})",
)
TASK = (rf"(?:then\s+)?(?:find|calculate|compute|what\s+is|evaluate)\s+"
        rf"(?:(?P<a>{SYMBOL})\s*(?:[·⋅]\s*(?P<b>{SYMBOL})|\s+dot\s+(?P<c>{SYMBOL})|\s+dotted\s+with\s+itself)"
        rf"|the\s+dot\s+product\s+of\s+(?P<left>{SYMBOL})\s+(?:with\s+itself|and\s+(?P<right>{SYMBOL})))"
        rf"\s*[.?]?")
FORMS = tuple(re.compile(source + SEPARATOR + TASK, re.I | re.ASCII) for source in SOURCES)
ARG = ("base",)
EXPRESSIONS = {"n": ARG, "n+n": ("add", ARG, ARG), "n*n": ("multiply", ARG, ARG),
               "n-n": ("subtract", ARG, ARG)}


def notation(text):
    text = re.sub(r"\\(?:mathbf|vec)\{([a-zA-Z])\}", r"\1", text)
    return (text.replace(r"\|", "‖").replace("||", "‖").replace(r"\cdot", "·")
            .replace("$", "").strip())


def bind(prompt):
    if not isinstance(prompt, str) or len(prompt) > 420:
        return None
    source = notation(prompt)
    for form in FORMS:
        match = form.fullmatch(source)
        if match:
            names = [match[key] for key in ("var", "a", "b", "c", "left", "right") if match[key]]
            if len(set(names)) == 1:
                return match["var"], Fraction(match["n"])
    return None


def source_claim(text, expected, *, given_norm=None, symbol=None):
    """Require a concrete, unqualified concluding count and consistent result claims."""
    if len(text) > 8000 or re.search(r"\b(?:maybe|approximately|not enough|could be|instead|either)\b", text, re.I):
        return False
    cleaned = notation(text).replace("**", "")
    cleaned = re.sub(r"\\boxed\{(" + NUMBER + r")\}", r"\1", cleaned)
    cleaned = re.sub(r"\\[\[\]()]", "", cleaned)
    if given_norm is not None and symbol is not None:
        name = re.escape(symbol)
        self_product = name + r"\s*[·⋅]\s*" + name
        square_root = r"(?:sqrt|√)\s*\(\s*" + self_product + r"\s*\)"
        named_norm = r"‖\s*"+name+r"\s*‖"
        assignment = r"(?:"+named_norm+"|"+square_root+r")\s*=\s*("+NUMBER+r")(?![\d+*/^])"
        cleaned = re.sub(assignment, lambda m: " GIVEN_NORM " if Fraction(m[1])==given_norm else m[0], cleaned)
    number = r"([-+]?\d{1,18}(?:\.\d{1,12})?)"
    claims = re.findall(r"(?:=|\b(?:answer|result|value)(?:\s+is)?)\s*" + number
                        + r"(?=\s*(?:[.,!;]?(?:\s|$)|$))(?!\s*[\d+*^=/−-])", cleaned, re.I)
    end = re.search(r"(?:=|:\s*|\bis\s+|^)\s*" + number + r"\s*[.!]?\s*$", cleaned, re.I)
    if not end or Fraction(end[1]) != expected:
        return False
    return all(Fraction(v) == expected for v in claims)


def self_dot(norm):
    # Choose (0, norm) as a coordinate witness. All vectors with this real
    # Euclidean norm have the same self dot product by the norm identity.
    cartesian = (Fraction(0), norm)
    return sum(x * y for x, y in zip(cartesian, cartesian))


def handle(prompt, store, run, stage, admission):
    if (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_relations import lib as _rel_lib, raise_relations, take_json
        out = _C.c_void_p()
        rc = _rel_lib().anpm_scalar_relation_serve(
            str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out)
        )
        if rc == 0:
            return False
        if rc < 0:
            raise_relations(ValueError)
        data = take_json(out)
        bindings = data["bindings"]
        identity = data["contract_id"]
        stage("bind", "Bind the Euclidean norm and both vector operands", "ok", bindings)
        admission("hit", "Load the verified scalar relation", "ok", contract=CONTRACT, receipt_contract_id=identity)
        for ev in data.get("trace", ()):
            stage(ev["label"], "Evaluate the teacher's scalar graph", "ok", ev["details"])
        run.update(
            variant="euclidean_self_dot",
            route="moc",
            accepted=True,
            answer=data["answer"],
            bindings=bindings,
            program=data["program"],
            compiled_graph=data["compiled_graph"],
            contract_id=identity,
        )
        stage("finish", "Return the scalar product", "ok", {"answer": data["answer"]})
        return True
    frame = bind(prompt)
    if frame is None:
        return False
    record = store.lookup_execution(CONTRACT)
    if not record or not record.get("numeric_qualified"):
        return False
    symbol, norm = frame
    graph = record.get("graph") or {}
    canonical = pack(EXPRESSIONS["n*n"])
    if (graph.get("schema") != canonical["schema"] or graph.get("output") != canonical["output"]
            or list(graph.get("nodes", ())) != canonical["nodes"]):
        return False
    bindings = {"base": display(norm), "unit": "", "vector": symbol}
    stage("bind", "Bind the Euclidean norm and both vector operands", "ok", bindings)
    identity = contract_id(CONTRACT)
    admission("hit", "Load the verified scalar relation", "ok", contract=CONTRACT, receipt_contract_id=identity)

    def observe(label, details):
        stage(label, "Evaluate the teacher's scalar graph", "ok", details)

    answer, _ = execute(record["graph"], bindings, observe)
    run.update(variant="euclidean_self_dot", route="moc", accepted=True, answer=answer, bindings=bindings,
               program=record["program"], compiled_graph=record["graph"], contract_id=identity)
    stage("finish", "Return the scalar product", "ok", {"answer": answer})
    return True


def complete_worked_probe(specification):
    from moc_connected_teacher import request_teacher
    prompt, kind = specification if isinstance(specification, list) else (specification, "number")
    if kind=="ordinary":
        from moc_client import native_control
        from moc_connected_teacher import teacher_configuration
        reply = native_control(prompt, None, general_text=True)
        if reply.get("teacher_adapter")=="native":
            identity = teacher_configuration()
            if reply.get("response_model") != identity["model"]:
                raise ValueError("The ordinary teacher response does not match the selected native model")
            reply["teacher_identity"] = identity
    elif kind=="number":
        messages = [{"role":"system", "content":"Solve the question. Give a short calculation in ordinary text. "
                     "End with RESULT = <number> using the actual numeric answer."},
                    {"role":"user","content":prompt}]
        reply = request_teacher(messages, max_tokens=1024)
    else:
        raise ValueError("Unknown worked answer mode")
    return {"prompt":prompt, **{k:reply[k] for k in ("id","teacher_adapter","teacher_identity","teacher_provider","answer",
             "finish_reason","prompt_rows","decode_rows","elapsed_ms","usage") if k in reply}}


def worked_probe(prompt, kind="number"):
    from moc_ram_guard import require_headroom
    from moc_router_cycle import _watched_call
    return _watched_call("--scalar-probe-stdin", [prompt,kind], require_headroom, 180)


def independent_receipt(receipt, source, previous):
    from moc_connected_teacher import valid_meter
    return (bool(receipt.get("id")) and receipt["id"] not in {source["teacher_id"], *(w["id"] for w in previous)}
            and receipt.get("finish_reason")=="eos" and valid_meter(receipt)
            and receipt.get("teacher_adapter")==source.get("teacher_adapter","native")
            and (not source.get("teacher_identity") or source["teacher_identity"]==receipt.get("teacher_identity")))


def teach(item, store, guess, nominate):
    frame = bind(item["prompt"])
    if frame is None or item.get("image_present") or guess not in {"basic_math", "integer_expression"}:
        return None
    symbol, norm = frame
    decision = {"rules": [], "proposed_domain": guess}
    if not source_claim(item["teacher_answer"], self_dot(norm), given_norm=norm, symbol=symbol):
        return {**decision, "decision": "withheld", "reason": "Source answer lacked a consistent verified scalar result."}
    choices = [*EXPRESSIONS, "unknown"]
    question = ("Choose an expression giving the requested answer for ANY nonnegative value n of the "
                "given Euclidean norm. Reply with just one of " + ", ".join(choices) + ".\n"
                + item["prompt"] + "\nYour observed answer:\n" + item["teacher_answer"])
    expression = nominate(question, choices)
    if expression != "n*n":
        return {**decision, "decision": "withheld", "reason": "The proposed expression fails the Euclidean norm identity."}
    graph = pack(EXPRESSIONS[expression])
    witnesses = []
    for changed in [n for n in (3, 8, 5) if n != norm][:2]:
        prompt = f"The Euclidean length of vector t is {changed}. Find t · t."
        expected = self_dot(Fraction(changed))
        if bind(prompt) != ("t", Fraction(changed)):
            raise ValueError("Changed scalar example did not bind.")
        receipt = worked_probe(prompt)
        witnesses.append(receipt)
        if (not independent_receipt(receipt,item,witnesses[:-1])
                or not source_claim(receipt.get("answer",""), expected, given_norm=Fraction(changed), symbol="t")):
            return {**decision, "decision":"withheld", "quantity_probes":witnesses,
                    "reason":"Changed input disagreed with the coordinate witness or lacked complete teacher evidence."}
    evidence = {"teacher_request_id": item["teacher_id"], "teacher_answer_sha256": sha256(item["teacher_answer"].encode()).hexdigest(),
                "teacher_equation": expression, "proof": "Real Euclidean norm identity; variables on both sides of the dot coincide.",
                "teacher_adapter": item.get("teacher_adapter"), "review_id": item["id"], "witnesses": witnesses}
    prior = store.lookup_execution(CONTRACT)
    store.admit(CONTRACT, [node["op"] for node in graph["nodes"]], evidence, graph=graph)
    return {**decision, "decision": "verified" if prior else "admitted", "contract_id": contract_id(CONTRACT),
            "quantity_probes":witnesses, "reason": "The teacher's scalar graph passed source, symbol, norm, and changed-input checks."}
