"""Evaluate two to four self-contained percentage questions in one numerical request."""

from fractions import Fraction
from itertools import permutations
import os
import re
from time import perf_counter

from moc_context_links import contract_id
from moc_dendrite_numeric import NumericalRequest, numeric_ports
from moc_percentage import SUFFIX, bind, contract
from moc_ram import RamAdmissions
from moc_teacher_graph import SCHEMA, POLICY, SIGNS
from moc_temperature import display

EXAMPLE = (
    "A reservoir held 200 litres and lost 10 percent. What is the remaining volume? || "
    "A tank held 200 litres and increased by 10 percent. What is the new volume?"
)
AMOUNT_EXAMPLE = (
    "A reservoir held 200 litres and lost 10 percent. How much was lost? || "
    "A tank held 200 litres and increased by 10 percent. What is the new volume?"
)
RATE_MENTION = re.compile(r"\d\s*(?:%|per ?cent\b)", re.I)
DEPENDENT = re.compile(
    r"\b(?:previous|preceding|prior|above|earlier|latter|former|respectively|"
    r"that (?:answer|result)|its (?:answer|result)|same (?:tank|account|amount)|"
    r"first (?:answer|result)|second (?:answer|result))\b",
    re.I,
)


def sections(prompt):
    if not RATE_MENTION.search(prompt):
        return None
    explicit = "||" in prompt
    lines = (
        [p.strip() for p in re.split(r"\|\||\r?\n", prompt.strip())]
        if explicit
        else [p.strip() for p in prompt.splitlines() if p.strip()]
    )
    if len(lines) >= 2 and (
        any(bind(line) for line in lines) or len([x for x in lines if RATE_MENTION.search(x)]) >= 2
    ):
        return lines
    return None


def schedule(parts, request, ports=numeric_ports):
    # At most 24 orders. Keep the original order on ties. Validate both ends
    # before considering a dependency; execution checks each live binding again.
    edges = set()
    for i, (left, c, g) in enumerate(parts):
        for j, (right, d, h) in enumerate(parts):
            if i == j or c == d:
                continue
            for link in request.by_target.get(contract_id(d), ()):
                if link.parent != contract_id(c) or ports(link, c, g, d, h) is None:
                    continue
                roles = link.input_type.split(",")
                if all(
                    k in left and k in right and Fraction(left[k]) == Fraction(right[k]) for k in roles
                ):
                    if link.output_type != "quantity" or left["unit"] == right["unit"]:
                        edges.add((i, j))
    return max(
        permutations(range(len(parts))),
        key=lambda order: sum(order.index(a) < order.index(b) for a, b in edges),
    )


def bind_parts(questions, store):
    if not 2 <= len(questions) <= 4 or any(
        not q or DEPENDENT.search(q) or re.match(r"^(?:its|their|this|that)\b", q, re.I)
        for q in questions
    ):
        raise ValueError("Requires two to four independent, fully specified percentage questions")
    parts = []
    for q in questions:
        b = bind(q)
        if not b:
            raise ValueError("One question lacks a complete independent percentage binding")
        c = {**contract(b), "graph_schema": SCHEMA, "policy": POLICY}
        row = store.lookup_execution(c)
        if row is not None and not (row.get("graph") and row["numeric_qualified"]):
            raise ValueError("Unqualified pathway for " + b["operation"].replace("_", " "))
        parts.append((b, c, row["graph"] if row is not None else None))
    return parts


def evaluate(questions, store, *, backend=None):
    parts = bind_parts(questions, store)
    for binding, _, graph in parts:
        if graph is None:
            raise ValueError("Missing qualified pathway for " + binding["operation"].replace("_", " "))
    return evaluate_known(questions, parts, list(range(1, len(parts) + 1)), store, backend)


def evaluate_known(questions, parts, numbers, store, backend=None):
    request = NumericalRequest(store)
    order = schedule(parts, request, getattr(store, "numeric_ports", numeric_ports))
    backend = backend or os.getenv("ANPM_NUMERIC_BACKEND", "auto")
    if backend not in {"auto","native","python"}:
        raise ValueError("Unknown numerical backend")
    actual = "Python reference"
    cache_hit = False
    backend_reason = None
    results = None
    if backend != "python":
        from moc_native_arena import run_resident, NativeRangeError, NativeUnavailable
        try:
            ordered = [parts[i] for i in order]
            direct = getattr(store, "run_direct", None)
            if direct is not None:
                results, cache_hit, actual = direct(ordered, request.by_target)
            else:
                results, cache_hit = run_resident(store, ordered, request.by_target)
                actual = "C++ arena"
        except (NativeUnavailable, NativeRangeError) as exc:
            if backend == "native":
                raise
            backend_reason = str(exc)
    if results is None:
        results = [request.evaluate(parts[i][1], parts[i][0]) for i in order]

    output = [""] * len(parts)
    visits = []
    transfers = []
    for index, result in zip(order, results):
        b, c, g = parts[index]
        key = contract_id(c)
        reused = {row["target_node"]: row for row in result["reused"]}
        transfers.extend(result["reused"])
        values = result["node_values"]
        stages = []
        for i in result["executed_nodes"]:
            entry = g["nodes"][i]
            refs = entry["inputs"]
            received = reused.get(i)
            inputs = [str(received["value"])] if received else [display(values[j]) for j in refs]
            stages.append(
                dict(
                    node=i,
                    node_id=f"{key}/{i}",
                    operation=entry["op"],
                    operand_nodes=refs,
                    input_value=inputs,
                    output_value=display(values[i]),
                    candidate_only=False,
                    question_number=numbers[index],
                    execution="received" if received else "evaluated",
                )
            )
        output[index] = f"{display(result['value'])} {b['unit']}"
        if SUFFIX.search(questions[index].strip(" .?!")):
            # Render the validated symbolic program without reevaluating skipped arithmetic.
            terms = []
            for n in g["nodes"]:
                op = n["op"]
                if op in SIGNS:
                    left, right = n["inputs"]
                    term = f"({terms[left]} {SIGNS[op]} {terms[right]})"
                else:
                    term = n["value"] if op == "constant" else b[op]
                terms.append(term)
            output[index] += " · " + terms[g["output"]] + " = " + display(result["value"])

        visits.append(
            dict(
                contract=c,
                contract_id=key,
                question_number=numbers[index],
                nodes=stages,
                operations=result["operations"],
                bindings=b.copy(),
            )
        )
    return dict(
        numeric_backend=actual,
        prepared_plan_hit=cache_hit,
        backend_reason=backend_reason,
        questions=questions,
        answers=output,
        answer="\n".join(f"{n}. {answer}" for n, answer in zip(numbers, output)),
        visits=visits,
        numeric_transfers=transfers,
        schedule=[numbers[i] for i in order],
    )


def handle(prompt, store, reference, run, stage, admission, native_control, on_event, resolve_clause):
    qs = sections(prompt)
    if qs is None:
        return False
    run.update(
        variant="numeric_pair", skill="percentage_change", graph={"primitives": {}}, training_junctions=[]
    )
    run.pop("artifact_sha256", None)
    try:
        if not isinstance(store, RamAdmissions):
            raise ValueError("Numerical pathway RAM is unavailable")
        parts = bind_parts(qs, store)
        known = [i for i, (_, _, graph) in enumerate(parts) if graph is not None]
        if not known:
            raise ValueError("Missing qualified pathway for " + parts[0][0]["operation"].replace("_", " "))
        result = evaluate_known([qs[i] for i in known], [parts[i] for i in known],
                                [i + 1 for i in known], store)
    except (ValueError, LookupError, TypeError, ArithmeticError, OSError) as exc:
        reason = str(exc)
        stage("bind", "Bind independent questions", "deferred", {"reason": reason})
        admission("miss", "Paired percentage request deferred", "miss", reason=reason)
        run.update(reason=reason, route_kind="fallback", execution_route="ANPM → Inkling fallback")
        start = perf_counter()
        try:
            raw = native_control(
                prompt,
                reference,
                default_zone=run["default_zone"],
                general_text=True,
                on_event=on_event,
                max_tokens=2048,
            )
            run.update(
                answer=raw["answer"],
                ordinary_request_id=raw["id"],
                prompt_rows=raw["prompt_rows"],
                decode_rows=raw["decode_rows"],
                ordinary_wall_ms=(perf_counter() - start) * 1000,
                fallback_finish_reason=raw.get("finish_reason"),
            )
            stage(
                "native",
                "Inkling answered the full request",
                "executed" if raw.get("finish_reason") == "eos" else "incomplete",
                {"output": run["answer"], "request_id": raw["id"], "qualifying_pathway": False},
            )
        except (ValueError, RuntimeError, OSError) as exc:
            run.update(route="error", execution_route="Inkling request failed")
            stage("native", "Inkling request failed", "error", {"error": str(exc)})
        return True
    run.update(
        accepted=True,
        route="moc",
        route_kind="anpm_only",
        execution_route="ANPM only",
        answer=result["answer"],
        context_trace=result,
        reason=f"{len(result['numeric_transfers'])} observed inter-pathway transfers across the independently bound questions.",
    )
    stage(
        "plan",
        "Schedule independent calculations",
        "ok",
        {
            "execution_order": result["schedule"],
            "display_order": list(range(1, len(qs) + 1)),
            "observed_transfers": len(result["numeric_transfers"]),
            "numerical_executor": result["numeric_backend"],
            "prepared_plan_reused": result["prepared_plan_hit"],
            **({"selection_reason":result["backend_reason"]} if result["backend_reason"] else {}),
        },
    )
    for visit in result["visits"]:
        admission(
            "hit",
            "Load " + visit["contract"]["operation"].replace("_", " "),
            "ok",
            contract=visit["contract"],
            execution_route="ANPM only" if len(known) == len(qs) else "ANPM clause",
        )
        for n in visit["nodes"]:
            stage(
                f"numeric_{visit['question_number']}_{n['node']}",
                n["operation"],
                "reused" if n["execution"] == "received" else "ok",
                n,
            )
    run["program"] = [n["operation"] for v in result["visits"] for n in v["nodes"]]
    if len(known) < len(qs):
        complete_mixed(qs, parts, known, result, store, reference, run, stage, admission, resolve_clause, on_event)
        return True
    stage("native", "Inkling inference", "skipped", {"execution": run["reason"]})
    stage("finish", "Return answers in the requested order", "ok", {"answer": run["answer"]})
    return True


def complete_mixed(questions, parts, known, result, store, reference, run, stage, admission, resolve_clause, on_event):
    """All clauses bound independently; known answers are already computed in this request."""
    subtasks = [None] * len(questions)

    def record(index, answered_by, decision, answer, prompt_rows, decode_rows, **extra):
        row = dict(question_number=index + 1, prompt=questions[index], contract_id=contract_id(parts[index][1]),
                   answered_by=answered_by, decision=decision, answer=answer, prompt_rows=prompt_rows,
                   decode_rows=decode_rows, teacher_request_id=None)
        row.update(extra)
        subtasks[index] = row
        stage("subtask", f"Clause {index + 1} · {answered_by}", "ok" if answer else "error", row)

    for index, answer in zip(known, result["answers"]):
        record(index, "anpm", "hit", answer, 0, 0)

    native_ms = 0
    for index, question in enumerate(questions):
        if subtasks[index] is not None:
            continue
        # Re-enter the normal single-clause pathway. It rechecks the store, so
        # a duplicate operation admitted by an earlier clause can serve immediately.
        def report_stage(child_stage):
            name = child_stage["name"]
            details = child_stage["details"]
            if name in ("native", "admission", "dendrites") or ("node" in details and details.get("candidate_only")):
                stage(name, f"Clause {index + 1} · {child_stage['label']}", child_stage["status"],
                      {**details, "question_number": index + 1, "clause_stage_us": child_stage["elapsed_us"]})

        def clause_event(event):
            if event.get("kind") == "stage":
                report_stage(event["stage"])
            else:
                on_event({**event, "question_number": index + 1})

        child = resolve_clause(question, desktop_clock=reference, admissions_path=store, save=False,
                               default_zone=run["default_zone"], on_event=clause_event if on_event else None)
        if on_event is None:
            for child_stage in child["stages"]:
                report_stage(child_stage)
        local = child["route"] == "moc"
        native = child.get("native") or {}
        receipt = child.get("admission") or {}
        decision = receipt.get("decision", "unavailable")
        raw_answer = child.get("answer")
        complete = raw_answer and (local or native.get("finish_reason") == "eos")
        answer = raw_answer if complete else None
        # Only shorten answers whose numerical result was checked by this contract.
        if answer and decision in ("admitted", "hit") and not SUFFIX.search(question.strip(" .?!")):
            answer = answer.strip().splitlines()[0].partition(". ")[0].rstrip(".")
        if local:
            key = contract_id(parts[index][1])
            nodes = []
            for step in child["stages"]:
                data = step["details"]
                if "node" in data and not data.get("candidate_only"):
                    node = {**data, "node_id": f"{key}/{data['node']}", "question_number": index + 1,
                            "execution": "evaluated"}
                    nodes.append(node)
                    stage(f"numeric_{index + 1}_{data['node']}", step["label"], "ok", node)
            result["visits"].append(dict(contract=parts[index][1], contract_id=key, question_number=index + 1,
                                         nodes=nodes, bindings=parts[index][0]))
            result["schedule"].append(index + 1)
        native_ms += child.get("ordinary_wall_ms", 0)
        record(index, "anpm" if local else "inkling" if native else "error", decision, answer,
               child["prompt_rows"], child["decode_rows"], teacher_request_id=native.get("id"),
               teacher_answer=native.get("answer"), finish_reason=native.get("finish_reason"),
               reason=receipt.get("reason") or child.get("reason"))

    run["subtasks"] = subtasks
    for k in ("prompt_rows", "decode_rows"):
        counts = [row[k] for row in subtasks]
        run[k] = sum(counts) if None not in counts else None
    run["ordinary_wall_ms"] = native_ms
    outputs = [row["answer"] for row in subtasks]
    run["answer"] = "\n".join(f"{i}. {answer}" for i, answer in enumerate(outputs, 1)) if all(outputs) else None
    result.update(questions=questions, answer=run["answer"], answers=outputs)
    run["program"] = [n["operation"] for v in result["visits"] for n in v["nodes"]]
    all_local = all(row["answered_by"] == "anpm" for row in subtasks)
    complete = run["answer"] is not None
    run.update(accepted=all_local and complete, route="error" if not complete else "moc" if all_local else "hybrid",
               route_kind="anpm_only" if all_local else "hybrid_subtasks",
               execution_route="ANPM only" if all_local else "ANPM + Inkling · independent clauses",
               reason="Every clause has an answer." if complete else "A clause has no completed answer.")
    admission("subtasks", "Collect per-clause admission decisions", "ok" if complete else "error",
              decisions=[row["decision"] for row in subtasks], execution_route=run["execution_route"])
    stage("finish", "Return answers in the requested order", "ok" if complete else "error",
          {"answer": run["answer"], "execution_route": run["execution_route"]})
