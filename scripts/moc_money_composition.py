"""Execute previously admitted monetary transformations in the order bound from the request (C++20 libanpm_retail.so)."""
import ctypes as C
from fractions import Fraction
import hashlib
from itertools import permutations
import re
from time import perf_counter_ns

from moc_money_learning import (NUMBER, OPERATIONS, cents, compile_equation, contract, scalar_answer)
from moc_native_retail import lib as _retail_lib, raise_retail, take_json, to_json_bytes
from moc_ram import encode
from moc_teacher_graph import FUNCTION
from moc_temperature import display

AMOUNT = r"[0-9]{1,8}(?:\.[0-9]{1,2})?"
MONEY = rf"(?:usd\s+|\$\s*)({AMOUNT})"
OPEN = re.compile(rf"(?:a purchase starts at|the starting price is|an item costs)\s+{MONEY}\.\s+(.+)", re.ASCII)
QUESTION = re.compile(r"[.]\s+(?:what is the (?:new |final )?total|give the (?:final )?total)[?.!]?$")
FEE = re.compile(rf"add (?:a |an )?(?:fixed handling|handling|fixed) fee of {MONEY}")
DISCOUNT = re.compile(rf"(?:apply (?:a )?({AMOUNT})\s*(?:%|percent) discount|take ({AMOUNT})\s*(?:%|percent) off|apply a discount of ({AMOUNT})\s*(?:%|percent))")
ORDER = re.compile(r"\s*(?:,\s*(?:and )?then\s+|\s+(?:and then|then|followed by)\s+|,\s*followed by\s+)")
UNORDERED = re.compile(r"\s+and\s+|\s*,\s*")
BOUNDARY = "The requested sequence needs an explicit order (e.g. first charge the fee, then apply the discount)."


def action(text):
    text = text.strip().removeprefix("first ")
    m = FEE.fullmatch(text)
    if m:
        return "flat_fee", m[1]
    m = DISCOUNT.fullmatch(text)
    if m:
        n = next(s for s in m.groups() if s is not None)
        if Fraction(n) <= 100:
            return "discount", n
    return None


def parse(prompt):
    text = " ".join(prompt.casefold().split())
    start = OPEN.fullmatch(text)
    if not start:
        return None
    amount, body = start.groups()
    end = QUESTION.search(body)
    if not end:
        return {"reason":"The requested output or input clauses are outside the supported monetary contract."}
    instructions = body[:end.start()]
    steps = ORDER.split(instructions)
    unordered = len(steps) == 1 and bool(UNORDERED.search(instructions))
    if unordered:
        steps = UNORDERED.split(instructions)
    actions = [action(s) for s in steps]
    if len(actions) > 2 or any(a is None for a in actions):
        return {"reason":"Unable to bind each adjustment, its unit and its numeric argument."}
    if len(set(op for op,_ in actions)) != len(actions):
        return {"reason":"This composition version requires distinct adjustments."}
    order = [op for op, _ in actions]
    choices = [{"order":list(seq), "selected":not unordered and list(seq) == order}
               for seq in permutations(order)]
    if unordered:
        return {"reason":BOUNDARY, "plan_candidates":choices}
    return {"base":amount, "actions":actions, "plan_candidates":choices}


def evaluate(graph, amount, param, record_id, input_source=None):
    """Replay actual operands from the stored graph; runtime values are local to this request."""
    nodes = graph["nodes"]
    if graph.get("schema") != "anpm.expression-dag.v1" or not nodes or len(nodes) > 32 or graph["output"] != len(nodes)-1:
        raise ValueError("Invalid monetary graph structure")
    values, events, edges = [], [], []
    for i, node in enumerate(nodes):
        op = node["op"]
        refs = node["inputs"]
        if any(type(j) is not int or not 0 <= j < i for j in refs):
            raise ValueError("Invalid operand index")
        inputs = [values[j] for j in refs]
        producer_ids = [f"{record_id}/{j}" for j in refs]
        key = f"{record_id}/{i}"
        edges.extend({"source":source, "target":key, "slot":slot, "kind":"operand"}
                     for slot,source in enumerate(producer_ids))
        if op in FUNCTION and len(inputs) == 2:
            output = FUNCTION[op](*inputs)
        elif op == "base" and not refs:
            output = amount
            if input_source:
                edges.append({"source":input_source, "target":key, "slot":0, "kind":"pathway"})
                producer_ids = [input_source]
                inputs = [amount]
        elif op == "parameter" and not refs:
            output = param
        elif op == "constant" and not refs and node.get("value") in ("1","100"):
            output = Fraction(node["value"])
        else:
            raise ValueError("Unsupported node or arity in admitted monetary computation")
        values.append(output)
        events.append({"id":key, "op":op, "local_index":i, "contract_id":record_id,
                       "inputs":producer_ids, "input_values":[display(v) for v in inputs], "value":display(output)})
    return values[graph["output"]], events, edges


_ORIG_EVALUATE = evaluate


def compile_job(example, response, store, background_call=None):
    """Compile a durable teacher observation off the foreground inference path via C++20 libanpm_retail.so."""
    req = {"example": example, "response": response, "compile_only": True}
    out = C.c_void_p()
    rc = _retail_lib().anpm_money_learn(None, to_json_bytes(req), C.byref(out))
    if rc != 1:
        raise_retail(ValueError)
    compiled = take_json(out)
    if compiled.get("status") == "rejected":
        return compiled
    c = compiled["contract"]
    graph = compiled["graph"]
    evidence = compiled["teacher_evidence"]
    qualification = compiled["qualification"]
    prior = store.lookup_execution(c)
    if prior:
        for check in qualification["checks"]:
            value, _, _ = evaluate(prior["graph"], Fraction(check["base"]), Fraction(check["parameter"]), "check")
            if value != Fraction(check["expected"]):
                return {"status": "rejected", "contract": c, "reason": "Existing graph disagrees with qualification"}
        status, admitted = "known", prior["graph"]
    else:
        store.admit(c, [node["op"] for node in graph["nodes"]], evidence, graph=graph)
        status, admitted = "admitted", graph
    return {"status": status, "contract": c, "graph": admitted, "teacher_evidence": evidence,
            "qualification": qualification, "compiler_positions": 0}


def serve(store, prompt):
    """None denotes a different domain. A recognized but incomplete request carries an abstention reason."""
    if (evaluate is _ORIG_EVALUATE and hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        out = C.c_void_p()
        rc = _retail_lib().anpm_money_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), C.byref(out))
        if rc == 0:
            return None
        if rc == 1:
            return take_json(out)
        raise_retail(ValueError)
    start = perf_counter_ns()
    return serve_binding(store, parse(prompt), start)


def serve_binding(store, parsed, start):
    """Execute a jointly bound request through the stored graphs and retain its timing origin."""
    if parsed is None:
        return None
    result = {"accepted":False, "reason":parsed.get("reason"), "plan_candidates":parsed.get("plan_candidates",[]),
              "nodes":[], "edges":[], "pathways":[]}
    if result["reason"]:
        return result
    bind_done = perf_counter_ns()
    records = []
    try:
        for op, number in parsed["actions"]:
            c = contract(op)
            record = store.lookup_execution(c)
            if not record:
                result["reason"] = f"No admitted {OPERATIONS[op]['title'].lower()} pathway."
                return result
            record_id = hashlib.sha256(encode(c)).hexdigest()
            records.append((op, Fraction(number), c, record["graph"], record_id))
        lookup_done = perf_counter_ns()
        amount = Fraction(parsed["base"])
        source = None
        for op, param, c, graph, record_id in records:
            arg = amount
            amount, nodes, edges = evaluate(graph, amount, param, record_id, source)
            source = nodes[-1]["id"]
            result["pathways"].append({"contract":c, "contract_id":record_id, "operation":op,
                                       "input_value":display(arg), "parameter":display(param),
                                       "output_node":source,"output_value":display(amount)})
            result["nodes"].extend(nodes)
            result["edges"].extend(edges)
    except (ValueError, ArithmeticError, KeyError, OSError) as exc:
        result["reason"] = "Could not execute an admitted graph: " + str(exc)
        return result
    stop = perf_counter_ns()
    result.update(accepted=True, total=cents(amount), answer="USD "+cents(amount),
                  reason="All required pathways were admitted and the request specified their execution order.",
                  timings_ms={"bind":(bind_done-start)/1e6, "lookup":(lookup_done-bind_done)/1e6,
                              "execute_with_trace":(stop-lookup_done)/1e6, "total":(stop-start)/1e6})
    return result
