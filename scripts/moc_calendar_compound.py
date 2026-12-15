"""Compose independently scoped calendar questions on one request clock."""
import ctypes as C
import re

from moc_core import ZONE_RE, ZONES
from moc_live_router import default_calendar_request
from moc_native_domains_core import lib as _core_lib, raise_core, take_json as _core_take_json


def independent_questions(prompt):
    if not isinstance(prompt, str):
        return None
    out = C.c_void_p()
    rc = _core_lib().anpm_calendar_compound_parse(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    if rc == 0:
        return None
    return _core_take_json(out)["questions"]


def handle(prompt, store, reference, run, stage, admission, resolve_clause, on_event):
    questions = independent_questions(prompt)
    if not questions:
        return False
    run["variant"] = "calendar_compound"
    stage("plan", "Bind independent calendar questions", "ok", {
        "questions": questions, "shared_instant": reference.isoformat(), "default_zone": run["default_zone"]})
    subtasks = []
    zone = run["default_zone"]
    zone_source = None
    for number, question in enumerate(questions, 1):
        named = ZONE_RE.search(question)
        if named:
            zone = ZONES[named.group().casefold()]
            zone_source = number
        def report(event):
            if event["kind"] == "stage":
                step = event["stage"]
                stage(step["name"], f"Clause {number} · {step['label']}", step["status"],
                      {**step["details"], "question_number": number, "clause_stage_us": step["elapsed_us"]})
            elif on_event is not None:
                on_event({**event, "question_number": number})

        child = resolve_clause(question, admissions_path=store, desktop_clock=reference,
                               default_zone=zone, save=False, on_event=report)
        local = child["route"] == "moc"
        native = child.get("native") or {}
        receipt = child.get("admission") or {}
        complete = bool(child.get("answer")) and (local or native.get("finish_reason") == "eos")
        subtasks.append({"question_number": number, "prompt": question, "zone": zone, "zone_source_clause": zone_source, "answer": child["answer"] if complete else None,
                         "answered_by": "anpm" if local else "inkling" if native else "error",
                         "decision": receipt.get("decision"), "teacher_request_id": native.get("id"),
                         "contract": receipt.get("contract"), "bindings": child["bindings"],
                         "prompt_rows": child["prompt_rows"], "decode_rows": child["decode_rows"],
                         "elapsed_ms": child["elapsed_ms"], "ordinary_wall_ms": child.get("ordinary_wall_ms",0),
                         "program": child["program"] if local else child["candidate_program"]})
    run["subtasks"] = subtasks
    for key in ("prompt_rows", "decode_rows", "ordinary_wall_ms"):
        values = [s[key] for s in subtasks]
        run[key] = sum(values) if None not in values else None
    local_count = sum(s["answered_by"]=="anpm" for s in subtasks)
    complete = all(s["answer"] for s in subtasks)
    all_local = local_count == len(subtasks)
    if complete:
        answer = "\n".join(f"{s['question_number']}. {s['answer']}" for s in subtasks)
    else:
        answer = None
    if all_local:
        label = "ANPM only"
    elif local_count:
        label = "ANPM + Inkling · independent calendar questions"
    else:
        label = "Inkling · individual calendar questions"
    run.update(route=("error" if not complete else "moc" if all_local else "hybrid" if local_count else "inkling"),
               route_kind="anpm_only" if all_local else "hybrid_subtasks", execution_route=label,
               accepted=all_local and complete, answer=answer,
               program=[step for s in subtasks if s["answered_by"]=="anpm" for step in s["program"]])
    admission("subtasks", "Collect calendar pathway decisions", "ok" if complete else "error",
              decisions=[s["decision"] for s in subtasks], execution_route=label)
    stage("finish", "Return calendar answers in request order", "ok" if complete else "error",
          {"answer": answer, "execution_route": label})
    return True
