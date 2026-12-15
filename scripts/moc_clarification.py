"""Teacher-selected clarification actions with request-local guards (backed by C++20 libanpm_domains_core.so)."""
import ctypes as C
from dataclasses import dataclass
import os
from pathlib import Path

from moc_context_links import contract_id
from moc_graph_codec import CLARIFICATION
from moc_native_domains_core import lib as _core_lib, raise_core, take_json as _core_take_json, to_json_bytes as _core_json
from moc_ram import RamAdmissions

POLICY = "checked-clarification-v1"
SIGNATURES = {
    "missing_percentage_inputs": ((), "Missing change inputs"),
    "ask_change_inputs": (("Missing change inputs",), "Clarification"),
    "absent_oven_image": ((), "Missing oven image"),
    "ask_oven_image": (("Missing oven image",), "Clarification"),
    "unreadable_oven_setting": ((), "Unreadable oven setting"),
    "ask_legible_setting": (("Unreadable oven setting",), "Clarification"),
    "distinct_daily_increments": ((), "Unresolved event count"),
    "ask_daily_event_count": (("Unresolved event count",), "Clarification"),
}
ACTIONS = {
    "percentage_missing_base": (
        "missing_percentage_inputs",
        "ask_change_inputs",
        "Please provide the starting value and tell me which result you want.",
    ),
    "oven_missing_image": ("absent_oven_image", "ask_oven_image", "Please attach the oven image."),
    "oven_unreadable_setting": (
        "unreadable_oven_setting",
        "ask_legible_setting",
        "Please provide a clearer oven image or type the displayed setting and unit.",
    ),
}
TEACHER_POLICY = (
    " If you can answer from the supplied information, answer normally. If a clarification is required, "
    "choose the single applicable sentence below and return it verbatim as the entire answer. "
    "If none applies, answer in your own words.\n" + "\n".join(row[2] for row in ACTIONS.values())
)


@dataclass(frozen=True)
class Observation:
    reason: str
    value: object

    def contract(self):
        return {"domain": "clarification", "operation": self.reason, "policy": POLICY, "schema": CLARIFICATION}


def absent_image_reply(answer):
    if not isinstance(answer, str):
        return False
    return _core_lib().anpm_clarification_absent_image_reply(answer.encode("utf-8")) == 1


def percentage_observation(prompt):
    if not isinstance(prompt, str):
        return None
    out = C.c_void_p()
    rc = _core_lib().anpm_clarification_percentage_obs(prompt.encode("utf-8"), C.byref(out))
    if rc <= 0:
        return None
    d = _core_take_json(out)
    return Observation(d["reason"], d["value"])


def oven_observation(target, image, lines):
    if not isinstance(target, str):
        return None
    lines_json = None
    if lines is not None:
        arr = [
            {
                "text": l.text,
                "left": l.left,
                "top": l.top,
                "right": l.right,
                "bottom": l.bottom,
                "middle": getattr(l, "middle", (l.left + l.right) / 2),
            }
            for l in lines
        ]
        lines_json = _core_json(arr)
    out = C.c_void_p()
    rc = _core_lib().anpm_clarification_oven_obs(
        target.encode("utf-8"),
        str(image).encode("utf-8") if image is not None else None,
        lines_json,
        C.byref(out),
    )
    if rc <= 0:
        return None
    d = _core_take_json(out)
    return Observation(d["reason"], d["value"])


def graph_for(reason):
    if reason == "missing_equal_event_count":
        guard, action = "distinct_daily_increments", "ask_daily_event_count"
    else:
        guard, action, _ = ACTIONS[reason]
    return {"schema": CLARIFICATION, "output": 1, "nodes": [{"op": guard, "inputs": []}, {"op": action, "inputs": [0]}]}


def render(action, value):
    if action == "ask_daily_event_count":
        d1, d2 = value["possible_event_counts"]
        gap = value["final"] - value["initial"]
        unit = value["unit"]
        return (
            f"How many daily additions occur between the two totals? At {d1} additions the rate "
            f"would be {gap//d1} {unit} per day; at {d2}, it would be {gap//d2}. "
            "Using today's date through the next stated month-end gives no whole-number daily rate."
        )
    if action == "ask_change_inputs":
        return (
            f"What was the starting value before the {value}% change, and do you want the amount changed "
            "or the new total? For a new total, was it an increase or a decrease?"
        )
    scale = {"F": "Fahrenheit", "C": "Celsius"}[value]
    if action == "ask_oven_image":
        return f"Please attach an image of the oven display so I can give the setting in {scale}."
    if action == "ask_legible_setting":
        return f"I couldn’t read the labelled setting. Please provide a clearer image or type the value and unit for conversion to {scale}."
    raise ValueError("Unknown clarification action")


def try_serve(store, observed, run, stage, admission):
    if observed is None or not isinstance(store, RamAdmissions):
        return False
    obs_payload = {"reason": observed.reason, "value": observed.value}
    out = C.c_void_p()
    rc = _core_lib().anpm_clarification_try_serve(os.fsencode(store.path), _core_json(obs_payload), C.byref(out))
    if rc < 0:
        from moc_native_domains_core import last_error

        run["negative_lesson"] = {"decision": "unavailable", "reason": observed.reason, "error": last_error()}
        return False
    data = _core_take_json(out) if out.value else {}
    if rc == 0:
        from moc_native_domains_core import last_error

        err = last_error()
        if err:
            run["negative_lesson"] = {"decision": "unavailable", "reason": observed.reason, "error": err}
        elif data.get("negative_lesson"):
            run["negative_lesson"] = data["negative_lesson"]
        return False
    context = data["negative_lesson"]["contract"]
    key = contract_id(context)
    graph = data["compiled_graph"]
    answer = data["answer"]
    run.update(
        route=data["route"],
        route_kind=data["route_kind"],
        execution_route=data["execution_route"],
        negative_lesson=data["negative_lesson"],
        accepted=True,
        answer=answer,
        compiled_graph=graph,
        program=data["program"],
    )
    admission("hit", "Admitted clarification", "ok", contract=context, reason=observed.reason)
    for st in data["stages"]:
        stage(st["name"], st["label"], st["status"], st["details"])
    stage("native", "Inkling inference", "skipped", {"execution": "Verified clarification with current evidence"})
    stage("finish", "Answer from the clarification pathway", "ok", {"answer": answer})
    return True


def learn(store, observed, teacher, run, stage, admission):
    if observed is None or not isinstance(store, RamAdmissions) or run.get("negative_lesson", {}).get("decision") == "unavailable":
        return
    obs_payload = {"reason": observed.reason, "value": observed.value}
    out = C.c_void_p()
    rc = _core_lib().anpm_clarification_learn(
        os.fsencode(store.path), _core_json(obs_payload), _core_json(teacher), C.byref(out)
    )
    data = _core_take_json(out) if out.value else {}
    decision = data.get("decision", "unavailable" if rc < 0 else "rejected")
    context = data.get("contract") or observed.contract()
    message = data.get("reason", "Completed teacher clarification did not match the independently observed condition.")
    if decision == "admitted":
        run["candidate_program"] = data.get("candidate_program", [])
        # Sync resident store with C++ admitted checkpoint
        store.lookup_execution(context)
    run["negative_lesson"] = {"decision": decision, "reason": observed.reason, "contract": context}
    status = "ok" if decision == "admitted" else "abstain"
    admission(
        decision,
        "Teacher clarification",
        status,
        contract=context,
        reason=message,
        guard=observed.reason,
        teacher_request_id=teacher.get("id"),
    )
