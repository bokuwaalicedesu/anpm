"""Teacher-selected clarification actions with independently observed, request-local guards."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import re

from moc_context_links import contract_id
from moc_graph_codec import CLARIFICATION
from moc_ram import RamAdmissions

POLICY = "checked-clarification-v1"
# The packed opcode order is an on-disk ABI. New operations belong at the end.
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
    "percentage_missing_base": ("missing_percentage_inputs", "ask_change_inputs",
                                "Please provide the starting value and tell me which result you want."),
    "oven_missing_image": ("absent_oven_image", "ask_oven_image", "Please attach the oven image."),
    "oven_unreadable_setting": ("unreadable_oven_setting", "ask_legible_setting",
                                "Please provide a clearer oven image or type the displayed setting and unit."),
}
TEACHER_POLICY = (" If you can answer from the supplied information, answer normally. If a clarification is required, "
                 "choose the single applicable sentence below and return it verbatim as the entire answer. "
                 "If none applies, answer in your own words.\n" + "\n".join(row[2] for row in ACTIONS.values()))
MISSING_CHANGE = re.compile(
    r"(?:a|the) (?:rate|amount|quantity|value) (?:has changed|changed) by "
    r"(?P<rate>\d{1,3}(?:\.\d{1,4})?)\s*(?:percent|per cent|%)\s*[.?!,;]\s*"
    r"(?:how much(?: is that)?|what(?: is|'s) the result)\??", re.ASCII | re.I)


# Parse only factual absence and direct requests to supply a missing image.
# Full sentence matching keeps a good first clause from masking a guess later.
IMAGE = (r"(?:(?:the|a|an|any|your) )?(?:(?:required|attached|oven|display) )*"
         r"(?:png(?: image)?|image|photo(?:graph)?|picture|attachment|oven display/png)"
         r"(?: of (?:the |your )?oven(?: display| dial)?)?")
SETTING = r"(?:the |its )?(?:oven(?:'s)? )?(?:setting|temperature|reading)(?: in (?:degrees? )?(?:fahrenheit|celsius|°[fc]))?"
UNRESOLVED = r"(?:cannot|can't|could not|couldn't) be (?:read|determined|identified|given)"
ABSENT = (rf"(?:no {IMAGE} (?:(?:is|was|has been) )?(?:provided|supplied|attached|uploaded)"
          rf"|{IMAGE} (?:is|was) (?:missing|absent|not (?:provided|supplied|attached|uploaded))"
          rf"|{IMAGE} (?:wasn't|hasn't been|isn't) (?:provided|supplied|attached|uploaded))")
ABSENT_SENTENCE = re.compile(
    rf"(?:missing information:\s*)?(?:{ABSENT}(?:,? so {SETTING} {UNRESOLVED})?"
    rf"|{SETTING} {UNRESOLVED} (?:because|since) {ABSENT}"
    rf"|(?:please |could you |can you )?(?:attach|upload|provide|send) {IMAGE})", re.ASCII)


def absent_image_reply(answer):
    normalized = " ".join(answer.casefold().replace("’", "'").split())
    if not normalized or len(normalized) > 360:
        return False
    sentences = re.split(r"[.!?]\s+", normalized.rstrip(".!?"))
    return 1 <= len(sentences) <= 2 and all(ABSENT_SENTENCE.fullmatch(s) for s in sentences)


@dataclass(frozen=True)
class Observation:
    reason: str
    value: str

    def contract(self):
        return {"domain": "clarification", "operation": self.reason, "policy": POLICY, "schema": CLARIFICATION}


def percentage_observation(prompt):
    match = MISSING_CHANGE.fullmatch(" ".join(prompt.strip().replace("’", "'").split()))
    if match and 0 < Decimal(match["rate"]) < 100:
        return Observation("percentage_missing_base", match["rate"])
    return None


def oven_observation(target, image, lines):
    if target not in ("F", "C"):
        return None
    if image is None:
        return Observation("oven_missing_image", target)
    if not lines:
        return None
    # Execute this guard on the current OCR output. A partially readable numeric
    # setting, a competing caption, or a different appliance needs its own policy.
    if not any(re.search(r"\boven\b", line.text, re.I) for line in lines):
        return None
    captions = [line for line in lines if line.text.strip().casefold() == "set temperature"]
    if len(captions) != 1:
        return None
    header = captions[0]
    values = [line.text for line in lines if line.top >= header.bottom and header.left <= line.middle <= header.right]
    # A readable operating mode or a temperature that the numeric adapter cannot
    # parse is a different case. Admit a blank field, a short fragment, or
    # punctuation only. Defer if a nearby numeric reading could resolve it.
    if any(re.search(r"\d", line.text) for line in lines if line.top >= header.bottom):
        return None
    if len(values) > 1:
        return None
    if values:
        fragment = values[0].strip().casefold()
        # OCR sometimes repeats a single glyph across two or three tokens.
        # Recognizable display modes, units and competing words stay unresolved.
        if any(token in {"on","off","hi","lo","low","eco","c","f","hot","min","max","med","fan","gas","air"}
               for token in fragment.split()):
            return None
        if not (re.fullmatch(r"[a-z]{1,3}|[-?.#*–—]+", fragment, re.ASCII)
                or re.fullmatch(r"([a-z])\1?(?:\s+\1{1,2}){1,2}", fragment, re.ASCII)):
            return None
    return Observation("oven_unreadable_setting", target)


def graph_for(reason):
    if reason=="missing_equal_event_count":
        guard, action="distinct_daily_increments","ask_daily_event_count"
    else:
        guard, action, _ = ACTIONS[reason]
    return {"schema": CLARIFICATION, "output": 1,
            "nodes": [{"op": guard, "inputs": []}, {"op": action, "inputs": [0]}]}


def render(action, value):
    if action=="ask_daily_event_count":
        d1,d2=value["possible_event_counts"]
        gap=value["final"]-value["initial"]
        unit=value["unit"]
        return (f"How many daily additions occur between the two totals? At {d1} additions the rate "
                f"would be {gap//d1} {unit} per day; at {d2}, it would be {gap//d2}. "
                "Using today's date through the next stated month-end gives no whole-number daily rate.")
    if action == "ask_change_inputs":
        return (f"What was the starting value before the {value}% change, and do you want the amount changed "
                "or the new total? For a new total, was it an increase or a decrease?")
    scale = {"F": "Fahrenheit", "C": "Celsius"}[value]
    if action == "ask_oven_image":
        return f"Please attach an image of the oven display so I can give the setting in {scale}."
    if action == "ask_legible_setting":
        return f"I couldn’t read the labelled setting. Please provide a clearer image or type the value and unit for conversion to {scale}."
    raise ValueError("Unknown clarification action")


def try_serve(store, observed, run, stage, admission):
    if observed is None or not isinstance(store, RamAdmissions):
        return False
    context = observed.contract()
    key = contract_id(context)
    try:
        record = store.lookup_execution(context)
    except (ValueError, OSError, ArithmeticError) as exc:
        run["negative_lesson"] = {"decision": "unavailable", "reason": observed.reason, "error": str(exc)}
        return False
    if record is None:
        return False
    graph = record.get("graph")
    if graph != graph_for(observed.reason):
        run["negative_lesson"] = {"decision": "unavailable", "reason": observed.reason, "error": "Incompatible stored graph"}
        return False
    output_node = graph["nodes"][graph["output"]]
    answer = render(output_node["op"], observed.value)
    medium = " + OCR" if observed.reason == "oven_unreadable_setting" else ""
    run.update(route="moc", route_kind="anpm_clarification", execution_route="ANPM clarification"+medium,
               negative_lesson={"decision":"hit","reason":observed.reason,"contract":context},
               accepted=True, answer=answer, compiled_graph=graph, program=record["program"])
    admission("hit", "Admitted clarification", "ok", contract=context, reason=observed.reason)
    for i, node in enumerate(graph["nodes"]):
        stage("node_"+str(i)+"_"+node["op"], node["op"].replace("_"," ").capitalize(), "ok",
              {"node":i,"node_id":f"{key}/{i}","operation":node["op"],"operand_nodes":node["inputs"],
               "input_value": [observed.value], "output_value":observed.value if i==0 else answer,
               "candidate_only":False})
    stage("native", "Inkling inference", "skipped", {"execution":"Verified clarification with current evidence"})
    stage("finish", "Answer from the clarification pathway", "ok", {"answer":answer})
    return True


def learn(store, observed, teacher, run, stage, admission):
    if observed is None or not isinstance(store, RamAdmissions) or run.get("negative_lesson",{}).get("decision") == "unavailable":
        return
    context = observed.contract()
    expected = ACTIONS[observed.reason][2]
    answer = (teacher.get("answer") or "").strip()
    teacher_agrees = absent_image_reply(answer) if observed.reason == "oven_missing_image" else answer == expected
    decision, message = "rejected", "Completed teacher clarification did not match the independently observed condition."
    # The real native endpoint reports its own route and evaluated positions.
    if (teacher.get("route") == "inkling" and teacher.get("finish_reason") == "eos" and teacher.get("id")
            and teacher.get("prompt_rows",0) > 0 and teacher_agrees):
        graph = graph_for(observed.reason)
        program = [n["op"] for n in graph["nodes"]]
        evidence = {"source":"visible teacher clarification; request-local guard",
                    "teacher_request_id":teacher["id"], "teacher_answer_sha256":sha256(answer.encode()).hexdigest(),
                    "checked_reason":observed.reason, "teacher_action":program[-1], "policy":POLICY,
                    "qualification_method":"ordinary visible response" if observed.reason=="oven_missing_image" else "selection from supplied actions"}
        try:
            store.admit(context, program, evidence, graph=graph)
        except (OSError, ValueError, ArithmeticError) as exc:
            decision, message = "unavailable", str(exc)
        else:
            run["candidate_program"] = program
            decision, message = "admitted", "Verified clarification action against current evidence."
    run["negative_lesson"] = {"decision":decision, "reason":observed.reason, "contract":context}
    status = "ok" if decision == "admitted" else "abstain"
    admission(decision, "Teacher clarification", status, contract=context, reason=message, guard=observed.reason,
              teacher_request_id=teacher.get("id"))
