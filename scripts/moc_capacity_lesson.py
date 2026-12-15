"""Learn an implication of a capacity/requirement comparison from a connected teacher.

The binder supplies units and roles. Changed-input observations determine the
response at each comparison outcome. Every published program must agree with
conservation of capacity, the original source and independent contrast probes.
"""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from hashlib import sha256
import re
from time import perf_counter

from moc_ram import encode
from moc_router_unanswered import completion_issue

UNITS = {"KB": 1000, "MB": 1000**2, "GB": 1000**3, "TB": 1000**4,
         "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}
NUMBER = r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?"
AMOUNT = rf"(?P<number>{NUMBER})\s*(?P<unit>[kmgt]i?b)"
NAME = r"(?P<resource>[a-z][a-z-]*(?: [a-z][a-z-]*){0,2}?)"
SUBJECT = r"(?:there (?:is|are)|(?:i|we|it) (?:have|has)|(?:my |our |the )?(?:pc|computer|laptop|desktop|system|server|machine|venue) has)"
RESOURCE = (
    rf"{SUBJECT} {AMOUNT} (?:of )?(?:(?:installed|available|usable) )?{NAME}(?: installed| available)?",
    rf"(?:my |the )?(?:installed|available|usable) {NAME}(?: capacity)? (?:is|totals) {AMOUNT}",
    rf"(?:my |the )?(?:machine|laptop|system|computer) (?:has|is equipped with) {AMOUNT} (?:of )?{NAME}",
)
DEMAND = (
    rf"(?:my |its |the |our )?(?:total )?peak (?:working set|footprint)(?: for the workload)? (?:is|reaches) {AMOUNT}",
    rf"(?:my |the |our )?(?:total |entire )?(?:workload|installation|install|job) (?:needs|requires|uses) {AMOUNT}(?: of {NAME})?(?: in total| total)?",
    rf"(?:my |the |our |its )?(?:total|combined) (?:active |peak )?(?:memory usage|memory demand|working set) (?:peaks at|is|reaches) {AMOUNT}",
    rf"(?:my |the |our |its )?(?:entire|combined) workload (?:peaks at|reaches) {AMOUNT}(?: of {NAME})?",
)
NCOUNT = rf"(?P<number>{NUMBER})"
COUNT_SUPPLY = rf"{SUBJECT} {NCOUNT} (?:available|usable) {NAME}"
COUNT_DEMAND = rf"(?:the |my |our )?(?:event|job|workload|group) (?:needs|requires) {NCOUNT} {NAME}(?: in total| total)?"
# Explicit capacity nouns keep scope bounded when a text contains other numbers.
# New count nouns need no arithmetic or output implementation.
DIGITAL = {"ram", "memory", "physical memory", "system memory", "disk space", "storage space",
           "storage", "disk storage", "cache space", "buffer space", "available memory"}
STOP = {"and", "or", "not", "but", "to", "than", "total", "need", "needs", "for", "extra"}
COUNT_RESOURCES = {"seats", "chairs", "desks", "slots", "parking spaces", "lockers", "shelves",
                   "rooms", "tickets", "berths", "storage bins"}
CANON = {"memory":"ram", "system memory":"ram", "physical memory":"ram",
         "disk storage":"disk space", "storage space":"disk space"}

# Parameter-independent arithmetic produces these signs. The teacher must
# learn the separate implication about what adding capacity can do.
STATE = ("SHORTAGE", "EXACT", "SPARE")
EFFECTS = ("HELP", "HEADROOM", "UNNEEDED", "UNKNOWN")
MECHANISMS = {
    "PAGING": "If memory pressure is causing paging, enough additional RAM can reduce paging. It cannot guarantee a speedup.",
    "INSTALL": "Sufficient additional free space could allow the data to fit. Installation can also have other requirements.",
    "ROOM": "Enough additional places could accommodate the unmet demand.",
    "OTHER": "This comparison only establishes the stated capacity limit.",
}
STEPS = ["read_capacity", "read_requirement", "compare_capacity"]
SAMPLES = ((37, 19), (17, 28), (21, 21), (63, 63), (51, 44), (23, 32))


def _amount(match):
    value = Decimal(match["number"])
    unit = match.groupdict().get("unit")
    if unit is None:
        if value != value.to_integral_value():
            raise ValueError("Fractional count capacity")
        return value, "count"
    # Preserve SI GB and IEC GiB, and decline an explicitly written bit unit.
    if unit[-1] != "B" and not unit.islower():
        raise ValueError("Bit and byte units are different")
    canonical = next(u for u in UNITS if u.lower()==unit.lower())
    return value * UNITS[canonical], canonical


@dataclass(frozen=True)
class Frame:
    resource: str
    capacity: Decimal
    demand: Decimal
    unit: str
    basis: str = "available"

    @property
    def label(self):
        return "RAM" if self.resource=="ram" else self.resource

    @property
    def contract(self):
        return dict(domain="capacity_comparison", operation="resource_fit", resource=self.resource,
                    dimension="count" if self.unit=="count" else "bytes", policy="role-contrast-v1")

    @property
    def contract_id(self):
        return sha256(encode(self.contract)).hexdigest()

    @property
    def rank(self):
        return int(self.capacity > self.demand) - int(self.capacity < self.demand)

    def show(self, value):
        with localcontext() as ctx:
            ctx.prec = 80  # Exact decimal output even when converting SI bytes into TiB.
            amount = format(value / UNITS.get(self.unit,1),"f")
        if "." in amount:
            amount = amount.rstrip("0").rstrip(".")
        return amount+" "+(self.resource if self.unit=="count" else self.unit)


def _question(prompt):
    match = re.fullmatch(
        r"(.+)[\s,.;!?]+(?:(?:would|will|can|could|does|would it help to) (.+?) (?:help|be useful)"
        r"|is (.+?) useful)\s*[?.!]*", prompt, re.I|re.S)
    if not match:
        return None
    request = (match[2] or match[3]).casefold()
    slot = re.fullmatch(r"(?:(?:adding|installing|getting) )?(?:more|extra|additional)(?: ([a-z][a-z -]*))?"
                        r"|(?:adding|installing) ([a-z][a-z -]*)",request)
    return (match[1], slot[1] or slot[2] or "") if slot else None


def _explicit(clause, patterns):
    for pattern in patterns:
        match = re.fullmatch(pattern,clause,re.I|re.ASCII)
        if match:
            return match
    return None


def bind(prompt):
    if not isinstance(prompt,str) or len(prompt)>1500:
        return None
    parsed = _question(" ".join(prompt.split()))
    if parsed is None:
        return None
    body, goal = parsed
    clauses = re.split(r"\s+and\s+|[,;]\s*|(?<!\d)\.\s*|\.(?!\d)\s*",body.rstrip(" .,;!?"), flags=re.I)
    if len(clauses)!=2:
        return None
    for a,b in (clauses,clauses[::-1]):
        a=a.strip()
        b=b.strip()
        cap=_explicit(a, RESOURCE)
        if cap:
            need=_explicit(b,DEMAND)
        else:
            cap=_explicit(a, (COUNT_SUPPLY,))
            need=_explicit(b, (COUNT_DEMAND,))
        if not (cap and need):
            continue
        raw=cap["resource"].casefold()
        if set(raw.split()) & STOP or raw not in (DIGITAL if cap.groupdict().get("unit") else COUNT_RESOURCES):
            continue
        resource=CANON.get(raw,raw)
        wanted=need.groupdict().get("resource")
        # A bare "working set" denotes memory here. Specific resource words
        # must agree on both sides, including when the clauses are reversed.
        if wanted and CANON.get(wanted.casefold(),wanted.casefold())!=resource:
            continue
        if not wanted and re.search(r"working set|peak footprint|memory usage|memory demand",b,re.I) and resource!="ram":
            continue
        if goal and CANON.get(goal,goal) not in (resource, raw) and not (goal=="space" and resource.endswith(" space")):
            continue
        try:
            capacity,unit=_amount(cap)
            demand,_=_amount(need)
        except ValueError:
            return None
        nominal=(resource=="ram" and not re.search(r"\b(available|usable)\b",a,re.I))
        return Frame(resource,capacity,demand,unit,"installed" if nominal else "available")
    return None


def _probe(call, reference, query, labels, primary, seen, receipts):
    from path_native_client import continue_visible_answer
    from moc_router_cycle import _check_ram
    _check_ram(10)
    with continue_visible_answer(query,"\n"):
        row=call(query,reference,general_text=True,max_tokens=128, answer_choices=labels)
    issue=completion_issue(row)
    if issue or row["id"] in seen or any(row.get(k)!=primary.get(k) for k in ("teacher_provider","teacher_adapter")):
        raise ValueError(issue or "Expected a distinct probe from the same connected teacher")
    value=row["answer"].strip().upper()
    if value not in labels:
        raise ValueError("Unrecognized teacher conclusion")
    seen.add(row["id"])
    receipts.append(dict(prompt=query,answer=value,id=row["id"],
                         prompt_positions=row["prompt_rows"],decode_positions=row["decode_rows"]))
    return value


def _reasoned_choice(call, reference, query, choices, primary, seen, probes):
    # A teacher can choose a first token before considering all roles. On a
    # conflict, let the same teacher complete a normal reasoned observation.
    prompt=(query+" Explain the reasoning briefly. End with a separate line that contains only "
            "FINAL=<letter>. Example format: FINAL=D. Decide the actual letter yourself.")
    from moc_router_cycle import _check_ram
    _check_ram(10)
    row=call(prompt,reference,general_text=True,max_tokens=900)
    issue=completion_issue(row)
    if issue or row["id"] in seen or any(row.get(k)!=primary.get(k) for k in ("teacher_adapter","teacher_provider")):
        raise ValueError(issue or "Invalid reasoned observation")
    answer=row["answer"].strip()
    tail=re.search(r"(?:^|\n)\s*[*`]*FINAL\s*=\s*([A-D])[*` .]*$", answer,re.I)
    seen.add(row["id"])
    probes.append(dict(prompt=prompt,answer=answer,id=row["id"],prompt_positions=row["prompt_rows"],
                       decode_positions=row["decode_rows"]))
    if not tail or tail[1].upper() not in choices:
        raise ValueError("Reasoned teacher response has no unambiguous final choice")
    return tail[1].upper()


def _description(resource):
    return (f"Could adding more {resource} help the stated workload under unchanged demand? "
            "Decide only whether extra capacity helps with the stated requirement. "
            "Choose HELP if it can ease an existing constraint, HEADROOM if it fits exactly and expansion "
            "gives a margin for peaks, UNNEEDED if expansion is unnecessary, or UNKNOWN if the supplied "
            "facts do not establish benefit. Never promise a measured speedup. ")


def learn(frame, question, primary, call, reference, probes):
    issue=completion_issue(primary)
    if issue:
        raise ValueError(issue)
    seen={primary["id"]}
    labels=list(EFFECTS)
    prefix=_description(frame.label)
    source_query=(prefix+"Classify the following answer. If it omits the conclusion or gives conflicting "
                  f"conclusions, choose UNKNOWN.\nQuestion: {question}\nAnswer: {primary['answer']}\n"
                  "Which label is supported by the answer? Reply with one label.")
    source_label=_probe(call,reference,source_query,labels,primary,seen,probes)
    if source_label=="UNKNOWN":
        raise ValueError("The teacher's original answer did not support a capacity conclusion")
    observed={}
    for i,(supply, demand) in enumerate(SAMPLES):
        rank=(supply > demand)-(supply < demand)
        unit=frame.label if frame.unit=="count" else "GB of "+frame.label
        parts=(f"Usable supply: {supply} {unit}.",f"Simultaneous total demand: {demand} {unit}.")
        margin = supply-demand
        arithmetic = (f"All demand fits with {margin} units to spare." if margin>0 else
                      f"{-margin} units of the requirement cannot fit." if margin<0 else
                      "All demand fits exactly. There is zero headroom.")
        query=(f"Would adding more {frame.label} help this workload? "
               +" ".join(parts if i<3 else parts[::-1])+" "+arithmetic+" The supply already accounts for reservations. "+
               " Which reply best addresses the current capacity constraint? "
               "A: Extra capacity can satisfy unmet demand. B: The present capacity already has a spare margin. "
               "C: It would provide headroom for growth at the exact-fit boundary. D: The information is insufficient. "
               "Select the single best answer, A, B, C or D.")
        choice=_probe(call,reference,query,list("ABCD"),primary,seen,probes)
        label={"A":"HELP","B":"UNNEEDED","C":"HEADROOM","D":"UNKNOWN"}[choice]
        def inconsistent(value):
            return (value=="UNKNOWN" or (value=="HELP" and rank>=0) or (value=="UNNEEDED" and rank<0)
                    or (i>=3 and value!=observed[rank]))
        if inconsistent(label):
            corrected=_reasoned_choice(call,reference,query,"ABCD",primary,seen,probes)
            label={"A":"HELP","B":"UNNEEDED","C":"HEADROOM","D":"UNKNOWN"}[corrected]
            if inconsistent(label):
                raise ValueError("Reasoned teacher could not confirm the capacity constraint")
        if i<3:
            observed[rank]=label
        elif observed[rank]!=label:
            raise ValueError("Frozen benefit prediction failed on changed values and clause order")
    if len(set(observed.values())) < 2:
        raise ValueError("The proposed relationship did not distinguish a shortage from spare capacity")
    if observed[frame.rank]!=source_label:
        query=(f"Original question: {question}\nTeacher's visible answer: {primary['answer']}\n"
               "Which statement does the answer actually support? A: More could relieve a current shortage. "
               "B: More only adds a reserve when current demand fits exactly. C: Extra capacity is unnecessary "
               "at this demand. D: The answer supplied no clear conclusion.")
        source_label=labels["ABCD".index(_reasoned_choice(call,reference,query,"ABCD",primary,seen,probes))]
        if observed[frame.rank]!=source_label:
            raise ValueError("Changed-input induction disagrees with the primary source")
    query=prefix+f"Usable supply: 46 units of {frame.label}. The workload's demand is unspecified. Which label is justified?"
    if _probe(call,reference,query,labels,primary,seen,probes)!="UNKNOWN":
        raise ValueError("Teacher assumed a missing requirement")
    # Seek a domain-specific mechanism separately. A signed difference alone
    # cannot tell us that extra RAM might reduce paging rather than disk usage.
    mechanisms=list(MECHANISMS)
    descriptions={
        "PAGING":"Reduce swapping memory pages between physical RAM and storage.",
        "INSTALL":"Provide enough free disk space to fit an installation.",
        "ROOM":"Create enough physical places or slots to fit demand.",
        "OTHER":"None of these mechanisms.",
    }
    questions=(
        f"Think about the resource named {frame.label}. If demand exceeds its available capacity,"
        " what specifically can increasing that resource accomplish?",
        f"A workload requires more {frame.label} than the system has. Which mechanism explains the benefit"
        f" from increasing {frame.label}?",
    )
    choices=(mechanisms,[mechanisms[i] for i in (2,3,0,1)])
    queries=[question+" "+" ".join(f"{letter}. {descriptions[option]}" for letter,option in zip("ABCD",options))
             for question,options in zip(questions,choices)]
    def mechanism_vote(index, reasoned):
        q=queries[index]+" Reply with A, B, C or D."
        if reasoned:
            value=_reasoned_choice(call,reference,q,"ABCD",primary,seen,probes)
        else:
            value=_probe(call,reference,q,list("ABCD"),primary,seen,probes)
        return choices[index]["ABCD".index(value)]
    first,second=(mechanism_vote(i,False) for i in range(2))
    if first!=second:
        first,second=(mechanism_vote(i,True) for i in range(2))
        if first!=second:
            raise ValueError("Changed scenario disagreed on the resource-specific mechanism")
    if ((first=="ROOM" and frame.unit!="count") or (first in ("PAGING","INSTALL") and frame.unit=="count")):
        raise ValueError("The proposed mechanism contradicts the bound resource dimension")
    # Only source-independent opcode IDs enter the stored program.
    return [*STEPS, "choose_effect_"+''.join(str(labels.index(observed[r])) for r in (-1,0,1)),
            "mechanism_"+first.lower()]


def evaluate(frame, program):
    if (len(program)!=5 or program[:3]!=STEPS or not re.fullmatch(r"choose_effect_[0-2]{3}",program[3])
            or program[4] not in ["mechanism_"+m.lower() for m in MECHANISMS]):
        raise ValueError("Invalid learned capacity program")
    codes=program[3][-3:]
    if len(set(codes))<2 or "0" in codes[1:] or codes[0]=="2":
        raise ValueError("Capacity benefit contradicts the comparison guards")
    effect=EFFECTS[int(codes[frame.rank+1])]
    mechanism=program[4][10:].upper()
    delta=frame.show(abs(frame.capacity-frame.demand))
    resource="RAM" if frame.resource=="ram" else frame.resource
    relation=("The shortfall is "+delta+".", "The stated requirement fits exactly, with zero headroom.",
              "There is "+delta+" of spare capacity.")[frame.rank+1]
    result={"HELP":"Extra capacity could ease this constraint. "+MECHANISMS[mechanism],
            "HEADROOM":"Extra capacity provides a margin for a larger demand.",
            "UNNEEDED":"For the stated demand, extra capacity is unnecessary."}[effect]
    answer=(f"{frame.basis.capitalize()} {resource}: {frame.show(frame.capacity)}. Total requirement: {frame.show(frame.demand)}. "
            +relation+" "+result)
    if frame.basis=="installed":
        answer+=" This comparison uses installed capacity. Hardware reservations can reduce usable RAM."
    return STATE[frame.rank+1],delta,answer


def handle(prompt,store,reference,run,stage,admission,call,budget,on_event=None):
    from moc_capacity_followup import bind as followup
    inherited = followup(prompt)
    if not inherited and isinstance(prompt, str):
        from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
        if store_is_native_ready(store):
            import ctypes as _C
            out = _C.c_void_p()
            rc = _sci_lib().anpm_capacity_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
            if rc == 1 and out.value:
                run.pop("artifact_sha256", None)
                run.update(graph={"primitives": {}}, training_junctions=[])
                apply_serve(take_json(out), run, stage, admission)
                return True
            if out.value:
                _sci_lib().anpm_science_free(out)
    frame = inherited[0] if inherited else bind(prompt)
    if frame is None:
        from moc_capacity_wording import candidate, resolve
        case=candidate(prompt)
        if case is None:
            return False
        result=resolve(case,store,reference,run,stage,admission,call,budget,on_event)
        if result is True:
            return True
        if result is None:
            return False
        frame=result
    detail=dict(resource=frame.resource,capacity=frame.show(frame.capacity),demand=frame.show(frame.demand),
                contract_id=frame.contract_id, basis=frame.basis)
    if inherited:
        detail["demand_source_turn"] = inherited[1]
    run.pop("artifact_sha256",None)
    run.update(variant="capacity_comparison",skill="capacity_comparison",capacity_comparison=detail,
               graph={"primitives":{}},training_junctions=[],bindings=detail.copy())
    stage("capacity_bind","Bind stated supply and simultaneous demand","ok",detail.copy())
    record=store.lookup_execution(frame.contract)
    if record:
        try:
            label,delta,answer=evaluate(frame,record["program"])
        except ValueError as exc:
            reason=str(exc)
        else:
            detail.update(result=label,gap=delta,effect=EFFECTS[int(record["program"][3][-3:][frame.rank+1])],node_ids=[0,1,2,3,4])
            admission("hit","Use the verified capacity relationship","ok",contract=frame.contract,**detail)
            for i,(name,value) in enumerate(zip(record["program"],(detail["capacity"],detail["demand"],frame.rank,detail["effect"],record["program"][4]))):
                stage(name,"Execute "+name.replace("_"," "),"ok",dict(node=i,output=value,operands=([],[],[0,1],[2],[3])[i]))
            run.update(accepted=True,route="moc",route_kind="anpm_only",execution_route="ANPM only",
                       program=record["program"],answer=answer)
            stage("native","Teacher inference","skipped",{"teacher_positions":0})
            return True
    else:
        reason="This resource has no verified capacity-to-benefit relationship."
    admission("miss","A capacity lesson needs the teacher","miss",reason=reason,contract=frame.contract)
    start=perf_counter()
    try:
        primary=call(prompt,reference,general_text=True,max_tokens=budget,on_event=on_event)
    except (OSError,RuntimeError,ValueError) as exc:
        run.update(route="error",reason=str(exc),prompt_rows=None,decode_rows=None)
        return True
    run.update(answer=primary["answer"],route=primary["route"],native=primary,prompt_rows=primary["prompt_rows"],
               decode_rows=primary["decode_rows"],ordinary_wall_ms=(perf_counter()-start)*1000)
    if record:
        return True
    probes=[]
    start=perf_counter()
    try:
        program=learn(frame,prompt,primary,call,reference,probes)
        evidence=dict(teacher_request_id=primary["id"],teacher_provider=primary.get("teacher_provider"),
                      teacher_adapter=primary.get("teacher_adapter"), source_prompt=prompt,source_answer=primary["answer"],validation="rank-transfer-missing-input-v1",
                      observations=probes)
        store.admit(frame.contract,program,evidence)
        detail.update(result=evaluate(frame,program)[0],node_ids=[0,1,2,3,4])
        admission("admitted","Learn capacity outcomes from changed teacher examples","ok",contract=frame.contract,**detail)
    except (OSError,RuntimeError,TypeError,ValueError) as exc:
        admission("rejected","Capacity lesson withheld","abstain",reason=str(exc),contract=frame.contract)
    run["qualification"]=dict(teacher_calls=len(probes),elapsed_ms=(perf_counter()-start)*1000,
        prompt_positions=sum(p["prompt_positions"] for p in probes),decode_positions=sum(p["decode_positions"] for p in probes),
        observations=probes)
    return True
