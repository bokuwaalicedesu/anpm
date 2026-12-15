"""Bind a bounded read-only oven/shopping plan and schedule its selected operations."""
from decimal import Decimal
from fractions import Fraction
import operator
import os
import re
from time import perf_counter

import moc_clarification as clarification
import moc_context_links as links
import moc_grounded as grounded
import moc_oven_composition as oven
from moc_ram import RamAdmissions
from moc_request_plan import Step, execute_plan, UNKNOWN

# These are control semantics for the admitted ports, not a learned language model.
COMPARISONS = {
    "above": operator.gt, "over": operator.gt, "greater than": operator.gt, "higher than": operator.gt,
    "below": operator.lt, "under": operator.lt, "less than": operator.lt, "lower than": operator.lt,
    "at least": operator.ge, "at most": operator.le,
}
COUNT = r"(?:[0-9]{1,4}|" + "|".join(grounded.QUANTITIES) + r")"
SCALE = r"(?:degrees? |°\s*)?(?:fahrenheit|celsius|f|c)"
READ = (
    rf"(?:please )?(?:read (?:the )?oven (?:temperature|setting)|what is the oven (?:setting|temperature)|"
    rf"give (?:me )?the oven temperature) in (?P<unit>{SCALE})(?: from the attached (?:display|image|photo))?"
)
IF = (
    rf"if (?P<reference>it|the oven temperature|the temperature|the setting|the reading) is "
    rf"(?P<comparison>{'|'.join(COMPARISONS)}) (?P<threshold>[+-]?[0-9]{{1,5}}(?:\.[0-9]{{1,4}})?)\s*"
    rf"(?P<threshold_unit>{SCALE})\s*,\s*(?:then )?(?:i need|use|select) (?P<yes>{COUNT}) bags? of oats"
    rf"[,.;]\s*(?:otherwise|else)\s*,?\s*(?:i need|use|select) (?P<no>{COUNT})(?: bags?(?: of oats)?)?"
)
OUTPUTS = r"(?:the )?temperature,\s*(?:(?:the )?number of bags(?: to buy)?|(?:the )?bag count),? and (?:the )?subtotal(?: before tax)?"
PRICE = r"(?:usd\s*|\$\s*)(?P<price>[0-9]{1,7}(?:\.[0-9]{1,2})?) (?:per|a) bag"
CONDITIONAL = re.compile(
    rf"(?:i am baking granola\. )?{READ}[?.!]\s*{IF}[.!]\s*"
    rf"(?:(?:at|the price is|janie's mill quotes)\s+){PRICE}[.,]\s*"
    rf"(?:give me|report|what (?:is|are)) {OUTPUTS}[.?!]?", re.I | re.ASCII
)
PARENT = {"domain":"request_plan","operation":"selected_oat_quantity","format":"Count","policy":"conditional-oats-v1"}
ROLE = "plan.v1.subtotal.multiply_price"
INPUT = "USD per bag,Count of oat bags"
OUTPUT = "USD subtotal"
RETAIL = grounded.contract({"domain":"retail"})


def unit(text):
    return re.sub(r"^(?:degrees?\s+|°\s*)", "", text.casefold())[0].upper()


def count(text):
    return int(text) if text.isdigit() else grounded.QUANTITIES.index(text.casefold()) + 1


def bind(prompt):
    text = " ".join(prompt.split()).replace("’", "'")
    conditional = CONDITIONAL.fullmatch(text)
    if conditional:
        b = conditional.groupdict()
        b.update(unit=unit(b["unit"]), threshold_unit=unit(b["threshold_unit"]),
                 comparison=b["comparison"].casefold(), yes=count(b["yes"]), no=count(b["no"]))
        if b["threshold_unit"] == b["unit"] and b["yes"] and b["no"]:
            return "conditional", b
        return None
    # Dispatch independent sibling clauses only if each fully binds to one supported task.
    clauses = re.split(r"(?<=[?.!])\s+", text)
    if len(clauses) == 2:
        for index in (0, 1):
            target = oven.bind(clauses[index])
            shopping = grounded.bind(clauses[1-index])
            if target and shopping and shopping["domain"] == "retail":
                return "independent", {"clauses":clauses, "oven_index":index, "unit":target}
    return None


def subtotal_port(graph):
    grounded.validate(graph, RETAIL["format"])
    nodes = graph["nodes"]
    index = oven.unique_op(graph, "multiply_price")
    price, quantity = nodes[index]["inputs"]
    if ([nodes[price]["op"], nodes[quantity]["op"]] != ["unit_price","bag_count"]
            or nodes[graph["output"]]["op"] != "quote_receipt"
            or nodes[graph["output"]]["inputs"][1:] != [quantity, index]):
        raise ValueError("Stored subtotal does not consume the expected ordered price and count")
    return index


def exportable(contract):
    # The input facility is defined by a stable grounded policy and receipt schema.
    # Independent compatible retail roots may exist and must not be silently preferred.
    return (contract.get("domain") == "retail" and contract.get("policy") == grounded.POLICY
            and contract.get("format") == RETAIL["format"])


def resolve_port(store, trace):
    targets = links.matching_targets(store.path, PARENT, ROLE, INPUT, OUTPUT)
    if targets:
        if len(targets) != 1:
            raise ValueError("Ambiguous subtotal dendrites")
        key = targets[0]
        if key == links.contract_id(RETAIL):
            # The canonical contract is already known. Its resident execution record
            # supplies the bytecode without opening the teaching checkpoint.
            target = RETAIL
            endpoint = store.lookup_execution_id(key)
        else:
            endpoint = store.lookup_id(key, include_evidence=False)
            target = endpoint["contract"] if endpoint else {}
        if not endpoint or not exportable(target):
            raise ValueError("Dendrite target is no longer an admitted retail port")
        if not links.resolve(store.path, PARENT, ROLE, target, INPUT, OUTPUT):
            raise ValueError("Invalid subtotal dendrite")
        index = subtotal_port(endpoint["graph"])
        trace["dendrite_hits"] += 1
        return target, index, "dendrite"

    trace["directory_lookups"] += 1
    # Discover by the receiving capability, ordered roles and quantity semantics.
    candidates = []
    for record in store.iter_records(include_evidence=False):
        if exportable(record["contract"]):
            try:
                index = subtotal_port(record["graph"])
            except (ValueError, KeyError, TypeError):
                continue
            candidates.append((record["contract"], index))
    if len(candidates) != 1:
        raise ValueError(f"Expected one qualified priced-oats port; found {len(candidates)}")
    # Qualify the adapter against integer cents independent of the Decimal executor.
    for cents, bags in ((0, 5), (317, 3), (850, 11)):
        obtained = grounded.multiply_price(Decimal(cents)/100, bags)
        if obtained * 100 != cents * bags:
            raise ValueError("Quoted price and selected bag count failed port qualification")
    return *candidates[0], "root_lookup"


def handle(prompt, store, reference, image, run, stage, admission, native_control, on_event, ask_moc):
    if not isinstance(store, RamAdmissions) or "oven" not in prompt.casefold() or "oats" not in prompt.casefold():
        return False
    plan = bind(prompt)
    nomination = None
    if plan is None:
        model_path = os.environ.get("ANPM_NEXT_CONCEPT_MODEL")
        if model_path:
            from moc_next_concept import nominate
            nomination = nominate(prompt, model_path)
            run["concept_nomination"] = nomination
            stage("concept_nomination", "Nominate the comparison operation", nomination["decision"], nomination)
            if nomination["decision"] == "accepted":
                plan = "conditional", nomination["binding"]
        if plan is None:
            from moc_phrase_learning import lookup as learned_plan
            plan = learned_plan(prompt, store, run, stage)
        if plan is None:
            return False
    kind, b = plan
    trace = {"kind":kind,"steps":[],"directory_lookups":0,"dendrite_hits":0,"bindings":dict(b),
             "requested_outputs":["temperature","bag_count","subtotal"] if kind=="conditional" else ["oven","retail"]}
    if nomination is not None:
        trace["nomination"] = nomination
    run.update(variant="request_planner_v1", skill="oven_retail", planner=trace, bindings=b,
               graph={"primitives":{}}, training_junctions=[])
    run.pop("artifact_sha256", None)

    def step(op, status, value=None, **fields):
        details = {"op":op,"status":status,"value":value,**fields}
        trace["steps"].append(details)
        stage("planner_"+op, op.replace("_"," ").capitalize(), status, details)

    step("bind","executed",kind,bindings=b,requested_outputs=trace["requested_outputs"])
    if kind == "independent":
        return independent(store, reference, image, run, stage, step, b, on_event, ask_moc)
    return conditional(store, reference, image, prompt, run, stage, step, b, admission, native_control, on_event)


def conditional(store, reference, image, prompt, run, stage, step, b, admission, native_control, on_event):
    # Build a typed, request-local plan. A skipped arm cannot supply a selected count.
    # Unresolved inputs propagate to consumers without being interpreted as false.
    unit = "Temperature " + b["unit"]
    slots = {"image":("Oven attachment", image), "threshold":(unit, b["threshold"]),
             "unit_price":("USD per bag", Decimal(b["price"])), "then_count":("Count", b["yes"]),
             "else_count":("Count", b["no"])}
    instructions = (
        Step("read_oven", unit, (("image", "Oven attachment"),)),
        Step("compare_temperature","Boolean", (("read_oven", unit),("threshold",unit))),
        Step("branch_true","Count",(("then_count","Count"),), when=("compare_temperature",True)),
        Step("branch_false","Count",(("else_count","Count"),), when=("compare_temperature",False)),
        Step("selected_count","Count", select=("compare_temperature","branch_true","branch_false")),
        Step("resolve_subtotal","Subtotal port",(("selected_count","Count"),)),
        Step("multiply_price","USD subtotal",(("unit_price","USD per bag"),("selected_count","Count"),
                                               ("resolve_subtotal","Subtotal port"))),
        Step("gather","Answer",(("read_oven",unit),("selected_count","Count"),("multiply_price","USD subtotal"))))
    trace = run["planner"]
    details = {}
    reading = {}
    endpoint = {}
    def execute(instruction, inputs):
        op = instruction.name
        if op == "read_oven":
            observed = oven.compose(store, inputs[0], b["unit"], allow_direct=True)
            reading.update(observed)
            root_trace = run["context_trace"] = observed["trace"]
            for node in root_trace["nodes"]:
                stage("node_"+node["id"], node["op"].replace("_"," ").capitalize(), "ok",
                      {"node":node["local_index"],"node_id":node["id"],"operation":node["op"],
                       "operand_nodes":node["inputs"],"output_value":node["value"],
                       "execution_us":node["execution_us"],"candidate_only":False})
            details[op] = {"unit":b["unit"],"nodes":[n["id"] for n in root_trace["nodes"]],"reason":observed["reason"]}
            return root_trace["result"] if observed["answer"] else UNKNOWN
        if op == "compare_temperature":
            value, threshold = inputs
            details[op] = {"reference":b["reference"],"inputs":[value,threshold],"unit":b["unit"],
                           "comparison":b["comparison"]}
            return COMPARISONS[b["comparison"]](Fraction(value), Fraction(threshold))
        if op in ("branch_true", "branch_false"):
            details[op] = {"item":"oats","unit":"bags"}
            return inputs[0]
        if op == "resolve_subtotal":
            try:
                contract, index, method = resolve_port(store, trace)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                details[op] = {"reason":str(exc)}
                return UNKNOWN
            target = f"{links.contract_id(contract)}/{index}"
            endpoint.update(contract=contract,index=index,target=target,method=method)
            details[op] = {"method":method,"node_id":target,"role":ROLE,"source_contract":PARENT,
                           "target_contract":contract,"input_type":INPUT,"output_type":OUTPUT}
            return target
        if op == "multiply_price":
            price, count, target = inputs
            total = grounded.multiply_price(price, count)
            details[op] = {"inputs":[str(price),count],"node_id":target,"price_source":"user","currency":"USD"}
            context, index = endpoint["contract"], endpoint["index"]
            key = links.contract_id(context)
            path_trace = run["context_trace"]
            path_trace["pathways"].append({"role":"quoted oat subtotal","contract":context,"contract_id":key})
            path_trace["nodes"].append({"id":target,"contract_id":key,"local_index":index,
                                        "op":"multiply_price","inputs":[],"value":f"{total:.2f}"})
            stage("node_"+target,"Multiply quoted price by selected count","ok",
                  {"node":index,"node_id":target,"operation":"multiply_price","input_value":[str(price),count],
                   "output_value":f"{total:.2f}","operand_nodes":["unit_price","selected_count"],"candidate_only":False})
            return f"{total:.2f}"
        if op == "gather":
            value, count, subtotal = inputs
            details[op] = {"outputs":{"temperature":value,"bag_count":count,"subtotal":subtotal}}
            return f"{value} °{b['unit']}, {count} bags of oats, USD {subtotal} before tax."
        raise ValueError("Unsupported conditional operation " + op)

    def observe(instruction, status, value):
        fields = details.get(instruction.name, {})
        # A port/read operation may run and independently refuse to supply an output.
        status = "blocked" if value is UNKNOWN and status == "executed" else status
        step(instruction.name, status, None if value is UNKNOWN else value, **fields,
             depends_on=dependencies(instruction))

    results = execute_plan(instructions, slots, execute, observe)
    temperature, qty = results["read_oven"], results["selected_count"]
    if temperature is UNKNOWN:
        reason = reading["reason"]
        missing = clarification.oven_observation(b["unit"], image, reading["lines"])
        if clarification.try_serve(store, missing, run, stage, admission):
            run["reason"] = reason
            return True
        # No completed temperature subtask to resume from. Preserve partial OCR
        # or obtain the ordinary grounded observer on a cold store before fallback.
        evidence = {"gate_reason":reason,"conditional_inputs":b}
        if image:
            evidence["attachment"] = str(image)
            lines = reading["lines"]
            if lines is None:
                try:
                    lines = grounded.read_ocr(image)
                except grounded.EXPECTED_ERRORS as exc:
                    evidence["OCR error"] = str(exc)
            if lines is not None:
                evidence["OCR from the attached PNG"] = [
                    {"text":line.text,"bounds":[line.left,line.top,line.right,line.bottom]} for line in lines]
        return teacher(prompt, evidence, reference, run, stage, step, native_control, on_event)

    trace["bindings"].update(temperature=temperature,bag_count=qty,price_source="user",currency="USD")
    if results["gather"] is UNKNOWN:
        question = f"At USD {slots['unit_price'][1]:.2f} per bag, what is the subtotal for {qty} bags of oats before tax?"
        partial = f"{temperature} °{b['unit']}, {qty} bags of oats."
        return teacher(question, {"price_source":"user","unit_price":b["price"],"selected_bags":qty},
                       reference, run, stage, step, native_control, on_event, partial=partial)

    if endpoint["method"] == "root_lookup":
        try:
            links.remember(store.path, PARENT, ROLE, endpoint["contract"], INPUT, OUTPUT)
            trace["dendrite_publication"] = "qualified"
        except (OSError, ValueError) as exc:
            trace["dendrite_publication"] = f"unavailable: {exc}"
    answer = results["gather"]
    run.update(accepted=True,route="moc",route_kind="conditional_plan",execution_route="ANPM + OCR",
               answer=answer,reason="Selected one temperature branch and bound the user's price to an admitted subtotal port",
               program=[n["op"] for n in run["context_trace"]["nodes"]])
    admission("hit","Verified retail subtotal port","ok",contract=endpoint["contract"],execution_route=run["execution_route"])
    stage("native","Inkling inference","skipped",{"execution":run["reason"]})
    stage("finish","Answer from conditional plan","ok",{"answer":answer})
    return True


def dependencies(instruction):
    refs = [source for source, _ in instruction.inputs]
    if instruction.when:
        refs.append(instruction.when[0])
    if instruction.select:
        refs.extend(instruction.select)
    return refs


def teacher(question, evidence, reference, run, stage, step, native_control, on_event, *, partial=None):
    run.update(accepted=False,route="hybrid" if partial else "inkling",
               route_kind="hybrid_subtasks" if partial else "fallback",
               execution_route="ANPM + Inkling subtotal" if partial else "ANPM → Inkling fallback")
    start = perf_counter()
    try:
        native = native_control(question, reference, default_zone=run["default_zone"], on_event=on_event,
                                max_tokens=2048, grounded_evidence=evidence)
    except (OSError, RuntimeError, ValueError) as exc:
        run.update(route="error",route_kind="error",execution_route="Inkling request failed",reason=str(exc),
                   answer=partial,prompt_rows=None,decode_rows=None)
        step("teacher_subtask","error",partial,reason=str(exc),prompt=question)
        return True
    run.update(native=native, ordinary_wall_ms=(perf_counter()-start)*1000,
               reason="Scoped subtotal fallback" if partial else evidence["gate_reason"],
               prompt_rows=native["prompt_rows"],decode_rows=native["decode_rows"])
    answer = native.get("answer")
    complete = native.get("finish_reason") == "eos" and bool(answer)
    run["answer"] = " ".join(filter(None,(partial, answer))) or None
    step("teacher_subtask","executed" if complete else "incomplete",answer, prompt=question, evidence=evidence,
         prompt_rows=run["prompt_rows"],decode_rows=run["decode_rows"])
    if not complete:
        run.update(route="error",route_kind="error",execution_route="Incomplete teacher result")
    stage("finish","Answer from request planner", "ok" if complete else "incomplete",{"answer":run["answer"]})
    return True


def independent(store, reference, image, run, stage, step, b, on_event, ask_moc):
    # Scope each sibling's evidence and execute the same typed request-local scheduler.
    names = ["oven_clause" if i == b["oven_index"] else "retail_clause" for i in range(2)]
    slots = {f"clause_{i}":("Question",q) for i,q in enumerate(b["clauses"])}
    instructions = [Step(name,"Subtask",((f"clause_{i}","Question"),)) for i,name in enumerate(names)]
    instructions.append(Step("gather","Answer",tuple((name,"Subtask") for name in names)))
    children = {}
    def execute(instruction, inputs):
        if instruction.name == "gather":
            return "\\n".join(f"{i}. {answer}" for i,answer in enumerate(inputs,1))
        oven_task = instruction.name == "oven_clause"
        child = ask_moc(inputs[0], desktop_clock=reference, default_zone=run["default_zone"], admissions_path=store,
                        grounded=True,image=image if oven_task else None,save=False,on_event=on_event)
        who = "anpm" if child["accepted"] else "inkling"
        subtask = {k:child.get(k) for k in ("prompt","answer","execution_route","prompt_rows","decode_rows","elapsed_ms","program")}
        subtask.update(answered_by=who,complete=bool(child.get("answer") and child["route"]!="error"
                       and child.get("native",{}).get("finish_reason","eos")=="eos"),
                       decision=child.get("admission",{}).get("decision"),teacher_request_id=child.get("native",{}).get("id"))
        children[instruction.name] = subtask
        for item in child["stages"]:
            if item["name"].startswith("node_"):
                stage(item["name"], item["label"], item["status"], {**item["details"],"subtask":instruction.name})
        return child["answer"] if subtask["complete"] else UNKNOWN

    def observe(instruction, status, value):
        child = children.get(instruction.name,{})
        fields = {k:child[k] for k in ("answered_by","program","prompt_rows","decode_rows") if k in child}
        step(instruction.name,status,None if value is UNKNOWN else value,depends_on=dependencies(instruction),**fields)

    results = execute_plan(instructions, slots, execute, observe)
    rows = [children[name] for name in names]
    complete = results["gather"] is not UNKNOWN
    authors = {row["answered_by"] for row in rows}
    local = complete and authors == {"anpm"}
    if not complete:
        route, kind, label = "error", "error", "Incomplete independent tasks"
    elif local:
        route, kind, label = "moc", "independent_plan", "ANPM + OCR and retail quote"
    elif len(authors) > 1:
        route, kind, label = "hybrid", "hybrid_subtasks", "ANPM and Inkling"
    else:
        route, kind, label = "inkling", "fallback", "ANPM → Inkling fallback"
    answer = results["gather"] if complete else "\\n".join(
        f"{i}. {row['answer']}" for i,row in enumerate(rows,1) if row["answer"])
    run.update(subtasks=rows,accepted=local,route=route,route_kind=kind,execution_route=label,
               program=[op for row in rows for op in row["program"]],answer=answer,
               reason="Independent oven and retail clauses gathered in requested order")
    for field in ("prompt_rows","decode_rows"):
        run[field] = sum(row[field] for row in rows) if all(row[field] is not None for row in rows) else None
    stage("finish","Independent task answers","ok" if complete else "incomplete",{"answer":answer})
    return True
