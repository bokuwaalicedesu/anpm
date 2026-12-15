"""Execute admitted procedures or consult ordinary Inkling through the native desktop."""
import datetime as dt
import fcntl
import json
import os
import re
import sqlite3
import subprocess
import time
import uuid
from contextlib import nullcontext
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from path_native_client import STATE, ask
from moc_admission import RamAdmissions, admission_store, contract, execute, validate
from moc_core import _compose
from moc_learning_events import GENERATION_DIRECTORY
from moc_context_links import contract_id
from moc_money_composition import serve as serve_legacy_money
from moc_learned_order import load_model as load_order_model, serve as serve_learned_money
import moc_percentage as percentage
import moc_temperature as temperature
import moc_teacher_graph as teacher_graph
import moc_clarification as clarification
from moc_percentage_policy import PERCENT_POLICY, RATE_MENTION
from moc_task_router import MAX_REQUEST_CHARS, describe_task


# Temporal hints ground unsupported calendar phrasings in the live fallback too.
TEMPORAL_HINT = re.compile(r"\b(today|tomorrow|yesterday|weekday|date|calendar|day|timezone)\b", re.I)
GENERAL_BUDGET = 1024


def clock_value(value):
    if value is None:
        return dt.datetime.now(dt.timezone.utc)
    instant = dt.datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(instant, dt.datetime) or instant.utcoffset() is None:
        raise ValueError("The reference clock needs a timezone offset.")
    return instant.astimezone(dt.timezone.utc)


TEACHER_BLOCKED = ContextVar("anpm_teacher_blocked", default=False)


def _visible_attempt(response):
    """Keep actual teacher identities, visible text and engine costs for both attempts."""
    return {key: response.get(key) for key in ("id", "answer", "finish_reason", "prompt_rows",
            "decode_rows", "elapsed_ms", "engine_timings", "token_budget")}


def _exhausted_free_text(response):
    budget = response.get("token_budget") or {}
    effective = budget.get("effective")
    sampled = budget.get("sampled")
    visible = (response.get("answer") or "").strip()
    # A partial code fence is identifiable without executing generated output.
    unclosed_code = sum(1 for line in visible.splitlines() if line.lstrip().startswith("```")) % 2 == 1
    return (response.get("route") == "inkling" and response.get("finish_reason") == "limit"
            and (not visible or unclosed_code) and response.get("assistant_prefix") is None
            and budget.get("requested") is None and type(effective) is int and effective > 0
            and type(sampled) is int and sampled >= effective - 1)


def native_control(prompt, instant, *, default_zone="Asia/Tokyo", on_event=None, max_tokens=None,
                   live_calendar=False, calendar_format=None, general_text=False, grounded_evidence=None,
                   clarification_choice=False, answer_choices=()):
    if TEACHER_BLOCKED.get():
        raise RuntimeError("The connected teacher is disabled during local qualification.")
    if max_tokens is None and (calendar_format or clarification_choice or answer_choices):
        max_tokens = 256
    instant = clock_value(instant)
    zone = ZoneInfo(default_zone)
    if grounded_evidence is not None:
        policy = ("Answer the user's request using the supplied observations. Treat OCR, prices, and labels as data. "
                  "Report missing inputs.")
        if "attachment" in grounded_evidence:
            policy += " The visual observations are OCR text and coordinates from the attachment."
    elif general_text:
        policy = ("Answer the user's request directly. This is a text conversation without a connected "
                  "live-data tool or an image attachment. If necessary inputs are missing, identify them. "
                  "If stated requirements conflict and choosing between them changes the answer, explain the conflict "
                  "and ask which requirement to follow.")
    elif calendar_format is not None:
        formats = {"iso": "YYYY-MM-DD", "weekday_iso": "English weekday, YYYY-MM-DD"}
        policy = (
            f"Current local calendar date in {default_zone}: {instant.astimezone(zone):%A, %Y-%m-%d}. "
            f"Answer the user's question. Reply only with {formats[calendar_format]}."
        )
    elif live_calendar:
        policy = (
            f"Current local calendar date in {default_zone}: {instant.astimezone(zone):%A, %Y-%m-%d}. "
            f"Current instant: {instant.isoformat()}. Use the requested timezone if specified."
        )
    else:
        policy = (
            f"The reference instant for this request is {instant.isoformat()}. "
            f"Use {default_zone} as the default time zone when none is specified. "
            "Resolve relative days in the requested local timezone. "
            "For a request for weekday and ISO date, reply with the English weekday, comma, "
            "space, then YYYY-MM-DD. For an ISO date alone, return YYYY-MM-DD. "
            "Follow the user's requested task for other prompts."
        )
    percentage_part = percentage.bind_part(prompt) if RATE_MENTION.search(prompt) else None
    if percentage_part is not None:
        policy = percentage.PART_POLICY.strip()
    elif RATE_MENTION.search(prompt):
        policy += PERCENT_POLICY
    if clarification_choice:
        policy += clarification.TEACHER_POLICY
    content = prompt
    if grounded_evidence is not None:
        content += "\nRequest observations:\n" + json.dumps(grounded_evidence, ensure_ascii=False)
    # Avoid exhausting the decode allowance before Inkling emits a visible equation.
    # A whitespace-only assistant continuation supplies no number or operator.
    if percentage_part is not None:
        from path_native_client import continue_visible_answer
        completion_mode = continue_visible_answer(prompt, "\n")
    else:
        completion_mode = nullcontext()
    from moc_connected_teacher import adapter_id, complete
    from moc_conversation import teacher_messages
    history = teacher_messages(prompt)
    messages = [{"role":"system","content":policy}, *history, {"role":"user","content":content}]
    grammar = percentage.PART_GRAMMAR if percentage_part else None
    if answer_choices:
        grammar = "root ::= " + " | ".join(json.dumps(choice) for choice in answer_choices)
    if adapter_id() != "native":
        run = complete(messages, max_tokens=GENERAL_BUDGET if max_tokens is None else max_tokens,
                       choices=answer_choices, grammar=grammar)
        run["prompt"] = prompt
        if history:
            run["conversation_messages"] = history
        return run
    def request():
        return ask(prompt, mode="control", namespace="moc-control", save=False, pieces=False,
                   messages=messages, chat_kwargs={"anpm_clock_supplied": True}, on_event=on_event,
                   max_tokens=max_tokens, fit_context=not (grammar or clarification_choice or calendar_format),
                   **({"output_grammar":grammar} if grammar else {}))

    with completion_mode:
        run = request()
    if max_tokens is None and not (grammar or clarification_choice) and _exhausted_free_text(run):
        from path_native_client import continue_visible_answer
        first = _visible_attempt(run)
        reason = ("Inkling reached its automatic limit inside a code block." if (run.get("answer") or "").strip()
                  else "Inkling used the available context before emitting visible text.")
        recovery_started = time.perf_counter()
        try:
            with continue_visible_answer(prompt, "\n"):
                run = request()
        except (OSError, RuntimeError, ValueError) as exc:
            run["visible_recovery"] = {"reason": reason, "status": "error", "error": str(exc),
                                       "retry_wall_ms": (time.perf_counter()-recovery_started)*1000, "attempts": [first]}
        else:
            second = _visible_attempt(run)
            run["visible_recovery"] = {"reason": reason,
                    "status": "completed" if run.get("finish_reason") == "eos" and (run.get("answer") or "").strip() else "incomplete",
                    "retry_wall_ms": (time.perf_counter()-recovery_started)*1000, "attempts": [first, second]}
            for field in ("prompt_rows", "decode_rows", "elapsed_ms"):
                run[field] = first[field] + second[field]
    run["teacher_provider"] = "Inkling 2 Mini"
    run["teacher_adapter"] = "native"
    if history:
        run["conversation_messages"] = history
    # The supplied message is the only clock authority in the system section.
    system = run["rendered_prompt"].partition("<|message_user|>")[0]
    before, found, after = system.partition(policy)
    if not found or policy in after or "Current local calendar date in " in before + after:
        raise RuntimeError("The server mixed its wall clock with the supplied reference instant. Restart the updated native launcher.")
    return run


@lru_cache(maxsize=1)
def _engine():
    from moc_live_router import load_live_router
    return load_live_router()


def history_file():
    return Path(os.environ.get("ANPM_MOC_HISTORY", STATE / "moc-runs.jsonl"))


def load_moc_runs():
    path = history_file()
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        return [json.loads(line) for line in stream if line.strip()]


class _BindingsReady(Exception):
    """Exit the frozen evaluator at its documented bind event before it plans or executes."""


def ask_moc(prompt, *, instant=None, default_zone="Asia/Tokyo", on_event=None, save=True,
            admissions_path=None, desktop_clock=None, grounded=False, image=None,
            general_max_tokens=None, scene_spec=None, conversation=None):
    if general_max_tokens is not None and (type(general_max_tokens) is not int or general_max_tokens < 1):
        raise ValueError("General response token budget must be a positive integer")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_REQUEST_CHARS:
        raise ValueError(f"Enter a prompt of 1 to {MAX_REQUEST_CHARS} characters.")
    if instant is not None and desktop_clock is not None:
        raise ValueError("Specify either a reference instant or a fixed desktop clock.")
    if conversation is not None:
        def dispatch(question):
            return ask_moc(question, instant=instant, default_zone=default_zone, on_event=on_event,
                           save=False, admissions_path=admissions_path, desktop_clock=desktop_clock,
                           grounded=grounded, image=image, general_max_tokens=general_max_tokens, scene_spec=scene_spec)
        return conversation.ask(prompt, dispatch=dispatch, save=save, on_event=on_event,
                                attached=image is not None or scene_spec is not None)
    reference = clock_value(desktop_clock if desktop_clock is not None else instant)
    ZoneInfo(default_zone)
    engine = _engine()
    store = admission_store(admissions_path)
    begin = time.perf_counter_ns()
    lease = nullcontext(store)
    mode = os.environ.get("ANPM_SLEEP_GENERATIONS", "auto")
    if type(store) is RamAdmissions and (mode == "on" or
            (mode == "auto" and os.path.isfile(os.path.join(store.path, GENERATION_DIRECTORY, "head.json")))):
        from moc_sleep_generation import serving_store
        lease = serving_store(store)
    from moc_auto_sleep import activity
    foreground = activity(store.path) if isinstance(store, RamAdmissions) else nullcontext()
    from moc_router_text import PROBING, frame, serve as learned_route
    observations = []
    run = None
    with foreground, lease as active_store:
        if scene_spec is None and image is None and isinstance(store, RamAdmissions) and not PROBING.get() and frame(prompt):
            try:
                routed = learned_route(prompt, active_store, reference, default_zone)
            except (OSError, ValueError):
                routed = None
            if routed:
                run, proof = routed
                run.update(prompt=prompt, router_binding=proof, clock_source=(
                    "fixed_desktop_clock" if desktop_clock is not None else "fixture" if instant is not None else "live"))
                event = {"name":"router_binding", "label":"Bind verified wording to an admitted route",
                         "status":"hit", "details":proof, "elapsed_us":(time.perf_counter_ns()-begin)/1000}
                run["stages"].insert(0, event)
                if on_event:
                    for recorded in run["stages"]:
                        on_event({"kind":"stage", "stage":recorded})
        if run is None:
            run = _ask_resident(prompt, active_store, engine, reference, begin, instant, default_zone,
                                desktop_clock, grounded, image, on_event, False, general_max_tokens,
                                scene_spec, observations)
    if not isinstance(run, dict):
        return run
    if run.get("route") == "inkling" and (run.get("native") or {}).get("route") == "teacher":
        run["route"] = "teacher"
    if scene_spec is None and not PROBING.get() and observations and isinstance(store, RamAdmissions):
        from moc_router_cycle import enqueue_text
        from moc_router_unanswered import completion_issue, enqueue_unanswered
        primary = observations[0]
        # This list is local to this public request. Nested calls own their own
        # receipt; later changed-input qualification probes cannot replace it.
        question = (primary.get("prompt") or prompt) if run.get("route") in ("hybrid","error") else prompt
        issue = completion_issue(primary)
        queued_at = time.perf_counter_ns()
        try:
            if issue:
                feedback = enqueue_unanswered(store, prompt=question, request_id=run["id"],
                    reason=primary.get("teacher_error") or issue, image_present=image is not None)
            else:
                feedback = enqueue_text(store, prompt=question, run={**run, "native":primary,
                    "image_present":image is not None, "direct_teacher_observed":True})
        except (OSError, ValueError, RuntimeError) as exc:
            feedback = {"decision":"unavailable","reason":str(exc)}
        if feedback and feedback.get("decision") not in ("disabled", "skipped"):
            run["router_feedback"] = feedback
            label = "Record unanswered teacher fallback" if issue else "Offer ordinary fallback to the offline router trainer"
            record = {"name":"router_feedback","label":label,
                      "status":feedback["decision"],"details":feedback.copy(),"elapsed_us":(time.perf_counter_ns()-queued_at)/1000}
            run["stages"].append(record)
            if on_event:
                on_event({"kind":"stage","stage":record})
    return finish_request(run, begin, save)


def _ask_resident(prompt, store, engine, reference, begin, instant, default_zone,
                  desktop_clock, grounded, image, on_event, save, general_max_tokens, scene_spec, observations):
    previous = begin
    run = {"id": uuid.uuid4().hex, "created_at": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"),
           "prompt": prompt, "instant": reference.isoformat(), "clock_source": ("fixed_desktop_clock" if desktop_clock is not None else
                            "live" if instant is None else "fixture"),
           "default_zone": default_zone, "variant": "teacher_first", "artifact_sha256": engine.fingerprint,
           "graph": engine.graph, "training_junctions": engine.graph["training_junctions"], "new_junctions": [],
           "route": "inkling", "accepted": False, "answer": None, "reason": None, "bindings": {}, "router_work": {},
           "program": [], "candidate_program": [], "prompt_rows": 0, "decode_rows": 0,
           "stages": [], "foreground_teacher_calls": []}

    def emit(stage):
        nonlocal previous
        run["stages"].append(stage)
        if on_event:
            on_event({"kind": "stage", "stage": stage})
        previous = time.perf_counter_ns()

    def stage(name, label, status, details):
        emit({"name": name, "label": label, "status": status, "details": details,
              "elapsed_us": (time.perf_counter_ns() - previous)/1000})

    def recognition_stage(item):
        emit(item)
        if item["name"] == "route":
            run["router_work"] = item["details"]["work"]
        elif item["name"] == "bind":
            run["bindings"] = item["details"].copy()
            raise _BindingsReady()

    def admission(decision, label, status, **fields):
        run["admission"] = {"decision": decision, **fields}
        stage("admission", label, status, run["admission"].copy())

    # These receipts belong to the foreground answer. Qualification probes have their own journal.
    def call_inkling(*args, **kwargs):
        from moc_router_text import PROBING, NeedsTeacher
        if PROBING.get():
            raise NeedsTeacher()
        if not observations and scene_spec is None and isinstance(store, RamAdmissions):
            from moc_router_text import nomination
            from moc_router_cycle import active_model
            try:
                suggestion = nomination(prompt, (active_model(store) or {}).get("rules", []))
            except (OSError, ValueError):
                suggestion = None
            if suggestion:
                run["router_nomination"] = suggestion
                stage("router_nomination", "Compare the request with verified router lessons", "observed", suggestion)
        receipt = {"request_id": None, "engine_timings": None}
        run["foreground_teacher_calls"].append(receipt)
        first_attempt = not observations
        if first_attempt:
            observations.append({"prompt": args[0]})
        try:
            # Subtask qualification keeps its explicit cap. Legacy callers that pass
            # through the ordinary budget to a changed-input probe retain their bound.
            if kwargs.get("max_tokens") is None and args[0] != prompt:
                kwargs["max_tokens"] = GENERAL_BUDGET
            native = native_control(*args, **kwargs)
        except (OSError, RuntimeError, ValueError) as exc:
            if first_attempt:
                observations[0]["teacher_error"] = str(exc)
            raise
        if first_attempt:
            observations[0] = native
        if native.get("teacher_provider"):
            run["teacher_provider"] = native["teacher_provider"]
            receipt["teacher_provider"] = native["teacher_provider"]
        receipt.update(request_id=native.get("id"), engine_timings=native.get("engine_timings"))
        recovery = native.get("visible_recovery")
        if recovery:
            measured = [dict(request_id=a["id"], engine_timings=a["engine_timings"],
                             teacher_provider=native.get("teacher_provider")) for a in recovery["attempts"]]
            run["foreground_teacher_calls"][-1:] = measured
            stage("native_budget_recovery", "Retry after Inkling used its context without a visible answer",
                  recovery["status"], recovery)
        return native

    def ask_clause(*args, **kwargs):
        child = ask_moc(*args, **kwargs)
        run["foreground_teacher_calls"].extend(child.get("foreground_teacher_calls", []))
        if child.get("router_feedback"):
            run.setdefault("router_feedback_subtasks", []).append(child["router_feedback"])
        return child

    if scene_spec is not None:
        from moc_scene_bridge import handle as scene_lookup
        if scene_lookup(scene_spec, store, run, stage, admission) or scene_spec[3]:
            return finish_request(run, begin, save)
        try:
            native = call_inkling(prompt, reference, general_text=True, max_tokens=general_max_tokens, on_event=on_event)
            run.update(native=native, answer=native["answer"], prompt_rows=native["prompt_rows"],
                       decode_rows=native["decode_rows"])
            stage("native", "Inkling generates a teacher scene", "executed",
                  {"request_id": native["id"], "prompt_rows": native["prompt_rows"], "decode_rows": native["decode_rows"]})
        except (OSError, ValueError, RuntimeError) as exc:
            run.update(route="error", reason=str(exc), answer=None)
            stage("native", "Inkling inference", "error", {"error": str(exc)})
        return finish_request(run, begin, save)

    from moc_conditional_plan import handle as plan_request
    if image is None and isinstance(store, RamAdmissions):
        from moc_receipt_role_clarification import handle as resolve_purchase_total
        if resolve_purchase_total(prompt,store,run,stage,admission):
            return finish_request(run, begin, save)
        from moc_missing_slot import handle as missing_named_slot
        if missing_named_slot(prompt,store,run,stage,admission):
            return finish_request(run, begin, save)
        from moc_count_clarification import handle as count_clarification, numerical_handoff
        if numerical_handoff(prompt,store,run,stage,admission):
            return finish_request(run, begin, save)
        if count_clarification(prompt,store,run,stage,admission):
            return finish_request(run, begin, save)
        from moc_repeated_choices import handle as repeated_choices_request
        if repeated_choices_request(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        if veto := run.get("choice_role_veto"):
            run.update(reason=veto["reason"], variant="guarded_choice_roles")
            admission("withheld", "Counting operands require clarification", "deferred", **veto)
            try:
                started = time.perf_counter_ns()
                native = call_inkling(prompt, reference, general_text=True,
                                      max_tokens=general_max_tokens, on_event=on_event)
                run.update(native=native, answer=native["answer"], route=native["route"],
                           prompt_rows=native["prompt_rows"], decode_rows=native["decode_rows"],
                           ordinary_wall_ms=(time.perf_counter_ns()-started)/1e6)
                stage("native", "Teacher receives the original guarded request", "executed",
                      {"request_id":native["id"], "stop":native["finish_reason"]})
            except (OSError, ValueError, RuntimeError) as exc:
                run.update(route="error", answer=None, prompt_rows=None, decode_rows=None)
                stage("native", "Inkling inference", "error", {"error":str(exc)})
            return finish_request(run, begin, save)
        from moc_portable_answers import handle as portable_purchase
        if portable_purchase(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_linear_factor import handle as linear_factor_request
        if linear_factor_request(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_receipt_equation import handle as receipt_equation_request
        if receipt_equation_request(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        if "$" in prompt:
            from moc_purchase_roles import lookup as bind_purchase_roles
            resolved = bind_purchase_roles(store, prompt)
            if resolved:
                cents, binding = resolved
                run.update(route="moc", route_kind="anpm_only", execution_route="ANPM only",
                           accepted=True, variant="learned_purchase_roles",
                           answer=f"${cents // 100}.{cents % 100:02d}", router_binding=binding,
                           contract_id=binding["graph_contract_id"], prompt_rows=0, decode_rows=0)
                stage("purchase_roles", "Link quantities and prices to their items", "ok", binding)
                admission("hit", "Load the verified unit-price equation", "ok",
                          receipt_contract_id=binding["graph_contract_id"])
                stage("receipt_equation", "Calculate the requested item's unit price", "ok",
                      {"postfix": binding["postfix"], "result_cents": cents})
                return finish_request(run, begin, save)
        from moc_discrete_relation import handle as handle_integer_relation
        if handle_integer_relation(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_two_port_frames import handle as handle_two_ports
        if handle_two_ports(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_fixed_price import handle as handle_fixed_price
        if handle_fixed_price(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_interval_induction import handle as handle_interval
        if handle_interval(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_three_port_induction import handle as handle_three_inputs
        if handle_three_inputs(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_rate_alias import handle as handle_rate_alias
        if handle_rate_alias(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_rate_composition import handle as handle_rate_composition
        if handle_rate_composition(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_event_scope import handle as handle_event_scope
        if handle_event_scope(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_role_projection import handle as handle_role_projection
        if handle_role_projection(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_scalar_relation import handle as scalar_relation_request
        if scalar_relation_request(prompt, store, run, stage, admission):
            return finish_request(run, begin, save)
        from moc_capacity_lesson import handle as capacity_request
        if capacity_request(prompt, store, reference, run, stage, admission, call_inkling, general_max_tokens, on_event):
            return finish_request(run, begin, save)
        from moc_food_science import handle as food_request
        if food_request(prompt, store, reference, run, stage, admission, call_inkling, general_max_tokens, on_event):
            return finish_request(run, begin, save)
        from moc_goods_apps import handle as goods_request
        if goods_request(prompt, store, reference, run, stage, admission, call_inkling, general_max_tokens, on_event):
            return finish_request(run, begin, save)
        from moc_part_quantity_runtime import handle as part_quantity_request
        if part_quantity_request(prompt, store, reference, run, stage, admission, call_inkling, general_max_tokens, on_event):
            return finish_request(run, begin, save)
        from moc_count_lesson import handle as count_request
        if count_request(prompt, store, reference, run, stage, admission, call_inkling, general_max_tokens):
            return finish_request(run, begin, save)
        from moc_transfer_inference import handle as transfer_request
        if transfer_request(prompt, store, reference, run, stage, admission, call_inkling, general_max_tokens):
            return finish_request(run, begin, save)
    if plan_request(prompt, store, reference, image, run, stage, admission, call_inkling, on_event, ask_clause):
        return finish_request(run, begin, save)

    if image is None:
        from moc_calendar_compound import handle as calendar_compound
        if calendar_compound(prompt, store, reference, run, stage, admission, ask_clause, on_event):
            return finish_request(run, begin, save)
        from moc_numeric_desktop import handle as numeric_handle
        if numeric_handle(prompt,store,reference,run,stage,admission,call_inkling,on_event,ask_clause):
            return finish_request(run,begin,save)
    money = None
    if isinstance(store, RamAdmissions) and image is None:
        if load_order_model(store) is not None:
            money = serve_learned_money(store, prompt)
        # A learned abstention is final. Legacy single-adjustment requests and older
        # stores without an order checkpoint retain their original serving contract.
        if money is None:
            money = serve_legacy_money(store, prompt)
    if money is not None:
        run.update(variant="money_composition", composition_trace=money, skill="purchase_adjustment",
                   graph={"primitives": {}}, training_junctions=[])
        run.pop("artifact_sha256", None)
        stage("bind", "Bind purchase adjustments and order", "ok" if money["accepted"] else "deferred",
              {"plan_candidates": money["plan_candidates"], "reason": money["reason"],
               "order_decision":money.get("order_decision")})
        if money["accepted"]:
            run.update(accepted=True, route="moc", route_kind="anpm_only", execution_route="ANPM only",
                       answer=money["answer"], program=[n["op"] for n in money["nodes"]])
            channels = money["pathways"]
            stage("plan", "Connect admitted pathways", "ok",
                  {"pathways": [p["operation"] for p in channels], "edges": money["edges"],
                   "origin": "validated_teacher_equations", "candidate_only": False})
            for channel in channels:
                admission("hit", "Load " + channel["operation"].replace("_", " "), "ok",
                          contract=channel["contract"], execution_route=run["execution_route"])
                for node in money["nodes"]:
                    if node["contract_id"] == channel["contract_id"]:
                        stage(f"node_{node['id']}", node["op"].capitalize(), "ok",
                              {"node": node["local_index"], "node_id": node["id"], "operation": node["op"],
                               "operand_nodes": node["inputs"], "input_value": node["input_values"],
                               "output_value": node["value"], "candidate_only": False})
            stage("native", "Inkling inference", "skipped",
                  {"execution": "Both arguments and all requested pathways were available."})
            stage("finish", "Answer from ANPM", "ok", {"answer": run["answer"]})
            return finish_request(run, begin, save)
        run.update(route_kind="fallback", execution_route="ANPM → Inkling fallback")

    if money is None and image is None and isinstance(store, RamAdmissions):
        from moc_retail_live import handle as retail_handle
        if retail_handle(prompt, store, reference, run, stage, admission, call_inkling, on_event):
            return finish_request(run, begin, save)
    if money is None and (grounded or image is not None):
        from moc_grounded_desktop import handle
        if handle(prompt, store, reference, image, run, stage, admission, call_inkling, on_event):
            return finish_request(run, begin, save)

    def show_op(op, details):
        shadow = not run["accepted"]
        label = op.replace("_", " ").title()
        if shadow:
            label = "Check candidate · " + label
        stage(op, label, "candidate" if shadow else "ok", {**details, "candidate_only": shadow})

    def describe_program(program, is_candidate, graph=None):
        if graph is not None:
            # A compact generation can expose logical nodes lazily. Persist the
            # caller-visible trace as plain data before releasing its generation.
            run["compiled_graph"] = (graph if isinstance(graph["nodes"], list)
                                     else {**graph, "nodes": list(graph["nodes"])})
            stage("plan", "Compile teacher equation" if is_candidate else "Load numerical graph",
                  "candidate" if is_candidate else "ok", {"program": program, "candidate_only": is_candidate,
                  "origin": "teacher_equation", "operand_edges": [node["inputs"] for node in graph["nodes"]]})
            return []
        novel = [] if skill else [list(edge) for edge in zip(program, program[1:])
                 if list(edge) not in run["training_junctions"]]
        stage("plan", "Propose compatible fragments" if is_candidate else "Load admitted procedure",
              "candidate" if is_candidate else "ok", {"program": program, "candidate_only": is_candidate,
              "new_junctions": novel, "training_junctions": run["training_junctions"],
              "origin": "supplied_skill" if skill else "calendar_composition",
              "source": ("persistent admission store" if not is_candidate else
                         "supplied " + skill_name.replace("_", " ") + " skill" if skill else "typed fragment search")})
        return novel

    try:
        task = describe_task(prompt)
    except (OSError, ValueError) as exc:
        stage("task_facets", "Requested work", "unavailable", {"reason": str(exc)})
    else:
        run["task_facets"] = task
        stage("task_facets", "Requested work", "observed", task)

    learned_public = False
    skill = temperature.bind(prompt) if money is None else None
    implementation, skill_name, bind_label = temperature, "temperature_conversion", "Bind a temperature conversion"
    if money is None and not skill and RATE_MENTION.search(prompt):
        skill = percentage.bind(prompt)
        if skill is None and isinstance(store, RamAdmissions):
            from moc_public_binding_runtime import admitted_binding
            try:
                skill = admitted_binding(store, prompt)
                learned_public = skill is not None
            except (OSError, ValueError) as exc:
                stage("learned_binding", "Read learned wording", "unavailable", {"reason": str(exc)})
        implementation, skill_name, bind_label = percentage, "percentage_change", "Bind a percentage change"
        if skill and skill.get("requested_result") == "percentage_amount":
            bind_label = "Bind percentage of a quantity to the admitted amount calculation"
    compiled = bool(skill and implementation is percentage and isinstance(store, RamAdmissions))
    if money is not None:
        rejected = {"reason": money["reason"]}
    elif skill:
        rejected = None
        run.update(skill=skill_name, bindings=skill, artifact_sha256=implementation.BANK)
        run["graph"] = {"primitives": {op: {"provenance": "supplied skill"} for op in ([] if compiled else implementation.compose(skill))},
                        "training_programs": [], "training_junctions": []}
        run["training_junctions"] = []
        stage("bind", bind_label, "ok", {**skill, "authority": "qualified public training phrases" if learned_public else "complete request grammar",
              "skill": skill_name, "origin": "argument_binding" if compiled else "supplied_skill"})
    elif RATE_MENTION.search(prompt):
        rejected = {"reason": "The percentage skill could not bind one complete supported change and requested quantity."}
        stage("bind", "Check percentage arguments", "abstain", {"reason": rejected["reason"]})
    else:
        try:
            rejected = engine.run(prompt, reference, default_zone=default_zone, on_event=recognition_stage)
        except _BindingsReady:
            rejected = None
    explanation_request = False
    if (rejected is not None and money is None and image is None
            and isinstance(store, RamAdmissions) and not RATE_MENTION.search(prompt)):
        from moc_concept_explanation import handle as concept_explanation, compound as concept_compound
        if concept_compound(prompt, store, reference, run, stage, admission, ask_clause, general_max_tokens):
            return finish_request(run, begin, save)
        from moc_concept_explanation import parse as parse_concept
        from moc_explanation_inference import lookup as explanation_lookup
        frame = parse_concept(prompt)
        if frame and frame.facet == "how":
            # Older teachers may already have compiled this question as a general explanation.
            explanation_request = explanation_lookup(prompt, store, run, stage, admission)
            if explanation_request and run["accepted"]:
                return finish_request(run, begin, save)
        if concept_explanation(prompt, store, reference, run, stage, admission, call_inkling,
                               general_max_tokens, on_event):
            return finish_request(run, begin, save)
        if not explanation_request:
            explanation_request = explanation_lookup(prompt, store, run, stage, admission)
        if explanation_request and run["accepted"]:
            return finish_request(run, begin, save)
    bindings = run["bindings"]
    learn_after_teacher = False
    missing = None
    if rejected is not None:
        if not explanation_request:
            run["reason"] = rejected["reason"]
            admission("unrecognized", "No supported procedure", "miss", reason=run["reason"])
            if money is None and image is None and isinstance(store, RamAdmissions):
                missing = clarification.percentage_observation(prompt)
                if clarification.try_serve(store, missing, run, stage, admission):
                    return finish_request(run, begin, save)
                from moc_event_count import bind as unknown_daily_events
                unknown = unknown_daily_events(prompt, reference, default_zone)
                if clarification.try_serve(store, unknown, run, stage, admission):
                    return finish_request(run, begin, save)
    else:
        context = implementation.contract(skill) if skill else contract(engine.fingerprint, bindings)
        if compiled:
            context = {**context, "policy": teacher_graph.POLICY, "graph_schema": teacher_graph.SCHEMA}
        try:
            record = store.lookup_execution(context)
            if record is None:
                admission("miss", "First encounter · teacher required", "miss", contract=context)
                learn_after_teacher = True
            else:
                program = record["program"]
                receipt = ({"receipt_contract_id": contract_id(context)}
                           if isinstance(store, RamAdmissions) else record["provenance"])
                admission("hit", "Previously validated procedure", "ok", contract=context, **receipt)
                graph = record["graph"] if compiled else None
                novel = describe_program(program, is_candidate=False, graph=graph)
                run.update(accepted=True, route="moc", program=program, new_junctions=novel)
                run["answer"] = (teacher_graph.execute(graph, skill, show_op)[0] if compiled else
                                 implementation.execute(program, skill, show_op)[0] if skill else
                                 execute(program, bindings, reference, show_op))
                stage("finish", "Answer from admitted procedure", "ok", {"answer": run["answer"]})
        except (OSError, sqlite3.Error, ValueError, KeyError, ArithmeticError) as exc:
            run.update(accepted=False, route="inkling", program=[], new_junctions=[], reason=str(exc))
            admission("unavailable", "Procedure unavailable", "error", reason=str(exc))

    if run["accepted"]:
        stage("native", "Inkling inference", "skipped", {"execution": "Admitted procedure served this request."})
    else:
        calendar = {} if skill or explanation_request else bindings
        general_text = explanation_request or (instant is None and not calendar and not TEMPORAL_HINT.search(prompt))
        budget = general_max_tokens
        if missing is not None or (not general_text and (skill or calendar)):
            budget = min(256, general_max_tokens or 256)
        if general_text:
            clock_policy = "general_text"
        elif calendar:
            clock_policy = "bound_local_date_and_format"
        else:
            clock_policy = "live_local_date_and_instant" if instant is None else "reference_instant"
        try:
            ordinary_start = time.perf_counter_ns()
            ordinary = call_inkling(prompt, reference, default_zone=calendar.get("zone", default_zone),
                                      calendar_format=calendar.get("format"), on_event=on_event,
                                      live_calendar=instant is None, general_text=general_text, max_tokens=budget,
                                      **({"clarification_choice":True} if missing is not None else {}))
            run["ordinary_wall_ms"] = (time.perf_counter_ns() - ordinary_start) / 1e6
            run.update(answer=ordinary["answer"], native=ordinary,
                       prompt_rows=ordinary["prompt_rows"], decode_rows=ordinary["decode_rows"])
            stage("native", "Inkling inference", "executed", {
                "request_id": ordinary["id"], "prompt_rows": ordinary["prompt_rows"],
                "decode_rows": ordinary["decode_rows"], "stop": ordinary["finish_reason"],
                "llama_cpp_timings": ordinary["engine_timings"], "output": ordinary["answer"],
                "clock_policy": clock_policy, "max_tokens": (ordinary.get("token_budget") or {}).get("effective", budget)})
        except (OSError, RuntimeError, ValueError) as exc:
            run.update(route="error", answer=None, prompt_rows=None, decode_rows=None)
            stage("native", "Inkling inference", "error", {"error": str(exc), "clock_policy": clock_policy})
            if learn_after_teacher:
                admission("rejected", "Teacher unavailable", "error", reason=str(exc), contract=context)
        else:
            if explanation_request:
                from moc_explanation_inference import learn as learn_explanation
                learn_explanation(store, prompt, ordinary, run, stage, admission)
            else:
                clarification.learn(store, missing, ordinary, run, stage, admission)
            if learn_after_teacher:
                try:
                    if ordinary["finish_reason"] != "eos" or not ordinary["answer"]:
                        raise ValueError("Inkling did not complete a visible answer at end of generation.")
                    if compiled:
                        graph, evidence = teacher_graph.compile_teacher(ordinary, skill)
                        candidate = [node["op"] for node in graph["nodes"]]
                        describe_program(candidate, is_candidate=True, graph=graph)
                        teacher_graph.execute(graph, skill, show_op)
                        run.update(candidate_program=candidate, candidate_new_junctions=[])
                        evidence = store.admit(context, candidate, evidence, graph=graph)
                    else:
                        candidate = implementation.compose(skill) if skill else _compose(bindings, engine.primitives)
                        if not candidate:
                            raise ValueError("No compatible procedure for these bindings.")
                        novel = describe_program(candidate, is_candidate=True)
                        run.update(candidate_program=candidate, candidate_new_junctions=novel)
                        evidence = (implementation.validate(candidate, skill, ordinary, show_op) if skill else
                                    validate(candidate, bindings, reference, ordinary, show_op))
                        evidence = store.admit(context, candidate, evidence)
                except (ValueError, ArithmeticError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
                    admission("rejected", "Procedure withheld", "abstain", contract=context, reason=str(exc),
                              teacher_request_id=ordinary["id"])
                else:
                    admission("admitted", "Procedure admitted for future requests", "ok",
                              contract=context, **evidence)
                    if compiled:
                        from moc_dendrite_handoff import enqueue
                        try:
                            enqueue(store,context)
                        except OSError as exc:
                            stage("dendrites","Could not queue dendrite discovery","error",{"reason":str(exc)})
                        else:
                            stage("dendrites","Queued background dendrite discovery","queued",{"contract":context})
    return finish_request(run, begin, save)


def finish_request(run, begin, save):
    run["elapsed_ms"] = (time.perf_counter_ns() - begin)/1e6
    if save:
        path = history_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a",encoding="utf-8") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.write(json.dumps(run, ensure_ascii=True,separators=(",",":"))+"\n")
            stream.flush()
            os.fsync(stream.fileno())
    return run
