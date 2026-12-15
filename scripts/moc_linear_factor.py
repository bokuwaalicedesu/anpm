"""A verified integer factor and two ordered quotients in a one-variable binomial."""

from dataclasses import dataclass
from hashlib import sha256
from math import gcd, lcm
from fractions import Fraction
from itertools import product
import re

from moc_context_links import contract_id


CONTRACT = {
    "domain": "basic_math",
    "operation": "factor_integer_linear_binomial",
    "policy": "primitive-integer-v1",
}
# Appended to the grounded codec vocabulary, separately from the vision teacher catalog.
SIGNATURES = {
    "linear_coefficient": ((), "Integer"),
    "constant_term": ((), "Integer"),
    "integer_gcd": (("Integer", "Integer"), "Integer"),
    "exact_quotient": (("Integer", "Integer"), "Integer"),
    "factor_form": (("Integer", "Integer", "Integer"), "Factor tuple"),
}
SCHEMA = "anpm.grounded-dag.v1"
NUMBER = r"[1-9][0-9]{0,8}"
POLYNOMIAL = rf"(?P<a>[+-]?(?:{NUMBER})?)\s*\*?\s*(?P<x>[A-Za-z])\s*(?P<sign>[+-])\s*(?P<b>{NUMBER})"
PREFIX = (
    r"(?:factor(?:i[sz]e)?(?:\s+completely)?(?:\s+(?:the\s+)?(?:following\s+)?(?:expression|binomial|polynomial))?"
    r"|(?:take|factor)\s+out\s+the\s+greatest\s+common\s+factor\s+(?:of|from))\s*:?\s*"
)
SOURCE = re.compile(PREFIX + POLYNOMIAL + r"\s*[.?]?", re.I | re.ASCII)
FORM = re.compile(rf"(?P<g>[+-]?{NUMBER})\s*\*?\s*\(\s*{POLYNOMIAL}\s*\)", re.ASCII)


@dataclass(frozen=True)
class Binomial:
    a: int
    x: str
    b: int


def clean(text):
    return (
        text.replace(r"\left", "")
        .replace(r"\right", "")
        .replace(r"\cdot", "*")
        .replace(r"\,", " ")
        .replace("−", "-")
        .replace("×", "*")
        .replace("$", "")
        .strip()
    )


def terms(match):
    coefficient = match["a"]
    return Binomial(
        int(coefficient + "1" if coefficient in ("", "+", "-") else coefficient),
        match["x"],
        (1 if match["sign"] == "+" else -1) * int(match["b"]),
    )


def bind(prompt):
    if not isinstance(prompt, str) or len(prompt) > 320:
        return None
    match = SOURCE.fullmatch(clean(prompt))
    return terms(match) if match else None


def valid_factors(frame, factored):
    outside, left, right = factored
    return (
        outside > 0
        and left * outside == frame.a
        and right * outside == frame.b
        and gcd(abs(left), abs(right)) == 1
    )


def canonical_sum_order(text):
    """Put the term containing the variable first inside a two-term parenthesis."""
    inverted = re.compile(rf"\(\s*(?P<b>[+-]?{NUMBER})\s*(?P<s>[+-])\s*"
                          rf"(?P<a>(?:{NUMBER})?)\s*\*?\s*(?P<x>[a-zA-Z])\s*\)")
    def reorder(m):
        coefficient = m["s"] + (m["a"] or "1")
        constant = int(m["b"])
        return f"({coefficient}{m['x']}{constant:+d})"
    return inverted.sub(reorder,text)


def read_factors(answer, frame):
    """Check the complete final result, reconstruct coefficients and keep symbol identity."""
    if len(answer) > 10000 or re.search(
        r"\b(?:might|maybe|approximately|either|or possibly)\b", answer, re.I
    ):
        return None
    text = canonical_sum_order(clean(answer)).replace("**", "").replace(r"\boxed{", "{")
    # All claimed factor forms must expand to the original coefficients.
    matches = list(FORM.finditer(text))
    if not matches or not re.fullmatch(r"[\s.!}\]\)\\]*", text[matches[-1].end() :]):
        return None
    for match in matches:
        inner = terms(match)
        g = int(match["g"])
        sign = -1 if g < 0 else 1
        before = text[: match.start()].rstrip()
        after = text[match.end() :].lstrip()
        if (
            inner.x != frame.x
            or not valid_factors(frame, (abs(g), sign * inner.a, sign * inner.b))
            or (match.start() and text[match.start() - 1].isalnum())
            or before.endswith(("*", "/", "^", "-", "+"))
            or text[: match.start()].rsplit("\n", 1)[-1].rstrip().endswith(")")
            or after.startswith(("*", "/", "^", "-", "+", "("))
        ):
            return None
    return (abs(g), sign * inner.a, sign * inner.b)


def explicit_final(answer, frame):
    """A corrected derivation may contain false starts. Verify every explicit final answer."""
    segments = re.split(
        r"\bfinal(?:\s+(?:factored\s+expression|factorization|answer|result))?\s*(?:[:=]|is\b)\s*",
        answer,
        flags=re.I,
    )
    if len(segments) == 1:
        return None
    finals = [read_factors(segment, frame) for segment in segments[1:]]
    return (
        finals[0] if finals[0] and all(value == finals[0] for value in finals) else None
    )


def scoped_equality(answer, frame):
    """Certify a requested equality even when followed by a different explicit hypothetical."""
    text = clean(answer)
    for marker in (r"\(", r"\)", r"\[", r"\]"):
        text = text.replace(marker, "")
    sections = re.split(
        r"(?:\.\s+|\n+)(?=if\s+(?:instead\s+)?you\s+meant\b)", text, flags=re.I
    )
    if len(sections) < 2 or len(sections) > 4:
        return None
    left, sep, right = sections[0].strip().partition("=")
    original = re.fullmatch(POLYNOMIAL, left.strip())
    if not sep or not original or terms(original) != frame:
        return None
    observed = read_factors(right.strip(), frame)
    if observed is None:
        return None
    # A hypothetical expression must name its own coefficients, symbol and degree.
    # Verify its stated factorization too. Arbitrary prose cannot demote a claim.
    mono = POLYNOMIAL.replace(
        r"(?P<x>[A-Za-z])",
        r"(?P<x>[A-Za-z])(?:\s*\^\s*(?:\{(?P<braced>[1-9]\d?)\}|(?P<power>[1-9]\d?)))?",
    )

    def signature(match):
        b = terms(match)
        return b.a, b.x, int(match["braced"] or match["power"] or "1"), b.b

    product_re = re.compile(rf"(?P<g>[+-]?{NUMBER})\s*\*?\s*\(\s*{mono}\s*\)")
    # Limit any descriptive suffix to a statement about the alternate factorization.
    tail = (
        r"(?:,\s*(?:not\s+)?(?:an?\s+)?(?:(?:common|factor|only|integer|complete|linear|quadratic)"
        r"[-\s]+)*(?:simplification|factori[sz]ation))?"
    )
    for section in sections[1:]:
        clause = re.fullmatch(
            r"if\s+(?:instead\s+)?you\s+meant\s+(.+?)\s*,\s*(?:then\s+)?"
            r"(?:that|it|this)\s+(?:would\s+be|factors?\s+as|is)\s+(.+?)"
            + tail
            + r"\s*\.?",
            section.strip(),
            flags=re.I,
        )
        if not clause:
            return None
        other = re.fullmatch(mono, clause[1])
        factored = product_re.fullmatch(clause[2])
        if not other or not factored:
            return None
        subject = signature(other)
        if subject == (frame.a, frame.x, 1, frame.b):
            return None
        outside = int(factored["g"])
        a, symbol, degree, b = signature(factored)
        if (outside * a, symbol, degree, outside * b) != subject:
            return None
    return observed


def certified_factors(answer, frame):
    if re.search(r"\b(?:if|assuming|unless|instead|perhaps)\b", answer, re.I):
        return scoped_equality(answer, frame)
    for equation in re.finditer(
        POLYNOMIAL + r"\s*=\s*(?=[+-]?\d+\s*\()", clean(answer)
    ):
        if terms(equation) != frame:
            return None
    return read_factors(answer, frame)


def source_claim(answer, frame):
    return certified_factors(answer, frame) is not None


DIVISORS = {
    "abs(a)": lambda a, b: abs(a),
    "abs(b)": lambda a, b: abs(b),
    "gcd(a,b)": gcd,
    "lcm(a,b)": lcm,
}
ORDERINGS = {
    "(g,b/g,a/g)": lambda g, a, b: (g, Fraction(b, g), Fraction(a, g)),
    "(g,a/g,b/g)": lambda g, a, b: (g, Fraction(a, g), Fraction(b, g)),
    "(g,a*g,b*g)": lambda g, a, b: (g, a * g, b * g),
    "(g,a/g,b)": lambda g, a, b: (g, Fraction(a, g), b),
}


def consistent(candidates, frame, observed):
    return [
        (div, order)
        for div, order in candidates
        if ORDERINGS[order](DIVISORS[div](frame.a, frame.b), frame.a, frame.b)
        == observed
    ]


def program(divisor, ordering):
    """A teacher choice determines a program inside the validated expression vocabulary."""
    if divisor != "gcd(a,b)" or ordering != "(g,a/g,b/g)":
        raise ValueError(
            "The divisor or quotient ordering cannot produce a primitive equivalent binomial."
        )
    nodes = [
        {"op": "linear_coefficient", "inputs": []},
        {"op": "constant_term", "inputs": []},
        {"op": "integer_gcd", "inputs": [0, 1]},
        {"op": "exact_quotient", "inputs": [0, 2]},
        {"op": "exact_quotient", "inputs": [1, 2]},
        {"op": "factor_form", "inputs": [2, 3, 4]},
    ]
    return {"schema": SCHEMA, "nodes": nodes, "output": 5}


def render_form(frame, values):
    g, a, b = values
    term = ("-" if a == -1 else "" if a == 1 else str(a)) + frame.x
    inner = term + (" + " if b > 0 else " - ") + str(abs(b))
    return inner if g == 1 else f"{g}({inner})"


def execute(graph, frame, observe=None):
    # Packed validators also check operand topology. Verify the operation
    # semantics and output expansion again when executing a recovered record.
    if graph != program("gcd(a,b)", "(g,a/g,b/g)"):
        raise ValueError("Unqualified integer factor graph")
    values = []
    for idx, node in enumerate(graph["nodes"]):
        op = node["op"]
        inputs = [values[r] for r in node["inputs"]]
        if op == "linear_coefficient":
            value = frame.a
        elif op == "constant_term":
            value = frame.b
        elif op == "integer_gcd":
            value = gcd(*inputs)
        elif op == "exact_quotient":
            value, rem = divmod(*inputs)
            if rem:
                raise ValueError("Factor leaves a remainder")
        else:
            value = tuple(inputs)
        values.append(value)
        if observe:
            observe(
                "node_" + str(idx),
                op,
                "ok",
                {
                    "node": idx,
                    "operation": op,
                    "operand_nodes": node["inputs"],
                    "input_value": inputs,
                    "output_value": value,
                },
            )
    factors = values[graph["output"]]
    if not valid_factors(frame, factors):
        raise ValueError(
            "Expansion disagrees with the source or has nonprimitive cofactors."
        )
    return render_form(frame, factors)


def handle(prompt, store, run, stage, admission):
    if (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_retail import lib as _retail_lib, raise_retail, take_json
        out = _C.c_void_p()
        rc = _retail_lib().anpm_linear_factor_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 0:
            return False
        if rc < 0:
            raise_retail(ValueError)
        data = take_json(out)
        stage("bind", "Bind a signed integer binomial", "ok", data["bindings"])
        cid = data["contract_id"]
        admission(
            "hit",
            "Load the verified factoring relation",
            "ok",
            contract=CONTRACT,
            receipt_contract_id=cid,
        )
        for ev in data.get("node_events", ()):
            det = dict(ev["details"])
            if isinstance(det.get("output_value"), list):
                det["output_value"] = tuple(det["output_value"])
            stage(ev["name"], ev["label"], ev["status"], det)
        run.update(
            route="moc",
            accepted=True,
            answer=data["answer"],
            bindings=data["bindings"],
            contract_id=cid,
            program=data["program"],
            compiled_graph=data["compiled_graph"],
            variant="linear_integer_factor",
        )
        stage(
            "finish",
            "Return the equivalent primitive factorization",
            "ok",
            {"answer": data["answer"]},
        )
        return True
    frame = bind(prompt)
    if frame is None:
        return False
    record = store.lookup_execution(CONTRACT)
    if not record or not record.get("numeric_qualified"):
        return False
    graph = record["graph"]
    if graph != program("gcd(a,b)", "(g,a/g,b/g)"):
        return False
    bindings = {
        "linear_coefficient": frame.a,
        "constant_term": frame.b,
        "symbol": frame.x,
    }
    stage("bind", "Bind a signed integer binomial", "ok", bindings)
    cid = contract_id(CONTRACT)
    admission(
        "hit",
        "Load the verified factoring relation",
        "ok",
        contract=CONTRACT,
        receipt_contract_id=cid,
    )
    answer = execute(graph, frame, stage)
    run.update(
        route="moc",
        accepted=True,
        answer=answer,
        bindings=bindings,
        contract_id=cid,
        program=record["program"],
        compiled_graph=graph,
        variant="linear_integer_factor",
    )
    stage(
        "finish",
        "Return the equivalent primitive factorization",
        "ok",
        {"answer": answer},
    )
    return True


def prior_ordinary_probe(item, store, prompt):
    """Earlier observed inference may be regraded without spending new teacher positions."""
    import json
    from moc_router_cycle import FOLDER

    origin = item.get("review_of")
    if not origin:
        return None
    # Both earlier revisions used the ordinary, unchanged word problems.
    for version in ("integer-linear-factor-review-v5","integer-linear-factor-review-v4"):
        key = version+"/"+origin
        digest = sha256(b"request" + bytes([0]) + key.encode()).hexdigest()
        path = store.path/FOLDER/"done"/(digest+".json")
        if not path.is_file():
            continue
        row = json.loads(path.read_bytes())
        if (row.get("review_of")!=origin or row.get("review_key")!=key or
                row.get("teacher_id")!=item["teacher_id"] or row.get("prompt")!=item["prompt"]):
            continue
        matches = [p for p in row.get("quantity_probes",[]) if p.get("prompt")==prompt]
        if len(matches)==1:
            return {**matches[0],"reused_from_review":matches[0].get("reused_from_review",row["id"])}
    return None


def teach(item, store, guess, nominate):
    frame = bind(item["prompt"])
    if frame is None or item.get("image_present"):
        return None
    decision = {"rules": [], "proposed_domain": guess}
    if not source_claim(item["teacher_answer"], frame):
        return {
            **decision,
            "decision": "withheld",
            "reason": "No consistent complete primitive factorization of the source.",
        }
    question = (
        "The source is a*x+b over the integers. Which reusable operation selects the positive outside "
        "coefficient g for complete factorization? Choose from the options.\nOriginal: "
        + item["prompt"]
        + "\nYour answer: "
        + item["teacher_answer"]
    )
    divisor = nominate(
        question, ["abs(a)", "abs(b)", "gcd(a,b)", "lcm(a,b)", "unknown"]
    )
    rule = nominate(
        "For the expression a*x+b and a positive common divisor g, which ordered tuple "
        "(outside factor, inner coefficient of x, inner constant) reconstructs the source?",
        ["(g,b/g,a/g)", "(g,a/g,b/g)", "(g,a*g,b*g)", "(g,a/g,b)", "unknown"],
    )
    from moc_scalar_relation import independent_receipt, worked_probe

    source = certified_factors(item["teacher_answer"], frame)
    candidates = list(product(DIVISORS, ORDERINGS))
    survivors = consistent(candidates, frame, source)
    selection = {
        "symbolic_nomination": [divisor, rule],
        "vocabulary": {"divisor": list(DIVISORS), "order": list(ORDERINGS)},
        "candidates": len(candidates),
        "source_survivors": len(survivors),
        "selection_survivors": [],
    }
    checks = []

    def withhold(reason):
        return {
            **decision,
            "decision": "withheld",
            "reason": reason,
            "factor_selection": selection,
            "quantity_probes": checks,
        }

    examples = [(28, -42), (18, 48), (-14, 21), (20, -25)]
    changed = [pair for pair in examples if pair != (frame.a, frame.b)][:3]
    for i, (a, b) in enumerate(changed):
        probe = Binomial(a, "j", b)
        prompt = f"Factor {a}j{b:+d}."
        if bind(prompt) != probe:
            raise ValueError("Changed coefficients did not bind.")
        if i == 2:
            if len(survivors) != 1:
                return withhold(
                    "The worked examples left multiple or inconsistent factor programs."
                )
            winner = survivors[0]
            try:
                graph = program(*winner)
            except ValueError as exc:
                return withhold(str(exc))
            selection["chosen_before_confirmation"] = list(winner)
        response = prior_ordinary_probe(item, store, prompt) or worked_probe(
            prompt, "ordinary"
        )
        independent = independent_receipt(response, item, checks)
        checks.append(response)
        observed = certified_factors(response.get("answer", ""), probe)
        if independent and observed is None:
            final = explicit_final(response["answer"], probe)
            if final:
                # Disambiguate a stated correction with three separate ordinary
                # requests. The explicit final must already be mathematically valid.
                from moc_scalar_relation import source_claim as read_number

                g, left, right = final
                roles = [
                    (
                        f"What is the greatest positive common divisor of {a} and {b}?",
                        g,
                    ),
                    (f"What is {a} divided by {g}?", left),
                    (f"What is {b} divided by {g}?", right),
                ]
                component_ids = []
                for question, value in roles:
                    component = worked_probe(
                        question + " Reply with the signed integer alone.", "ordinary"
                    )
                    independent = independent_receipt(component, item, checks)
                    checks.append(component)
                    component_ids.append(component.get("id"))
                    if not independent or not read_number(
                        component.get("answer", ""), value
                    ):
                        break
                else:
                    observed = final
                selection.setdefault("corrected_work", []).append(
                    {
                        "worked_id": response["id"],
                        "component_ids": component_ids,
                        "verified": observed is not None,
                    }
                )
        if not independent or observed is None:
            return withhold(
                "The changed-coefficient example did not establish an independent equivalent primitive result."
            )
        if i < 2:
            survivors = consistent(survivors, probe, observed)
            selection["selection_survivors"].append(len(survivors))
        elif execute(graph, probe) != render_form(probe, observed):
            return withhold(
                "Post-selection teacher verification contradicted the chosen program."
            )
    selected_divisor, selected_order = winner
    evidence = {
        "teacher_request_id": item["teacher_id"],
        "teacher_adapter": item.get("teacher_adapter"),
        "teacher_answer_sha256": sha256(item["teacher_answer"].encode()).hexdigest(),
        "proof": "Expanded integer coefficients match; the two cofactors are coprime.",
        "teacher_equation": selected_divisor + "; " + selected_order,
        "review_id": item["id"],
        "induction": selection,
        "changed_inputs": checks,
    }
    previous = store.lookup_execution(CONTRACT)
    store.admit(CONTRACT, [n["op"] for n in graph["nodes"]], evidence, graph=graph)
    return {
        **decision,
        "decision": "verified" if previous else "admitted",
        "contract_id": contract_id(CONTRACT),
        "factor_selection": selection,
        "quantity_probes": checks,
        "reason": "The examples identified one coefficient program; a further teacher answer confirmed it.",
    }
