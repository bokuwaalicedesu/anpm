"""Teach which counting rule needs clarification and bind it to a complete source frame."""
from math import comb, perm
from contextvars import ContextVar
import re

from moc_choice_role_forms import _frame, number_spans
from moc_context_links import contract_id

FORMAT = "count-clarification.v2"
CHOICES = ("order", "reuse")
STATES = ("unspecified", "contradictory")
OPTION_LABELS = {"order":("yes","no"), "reuse":("allow reuse","prohibit reuse")}
QUESTIONS = {
    "order": "Should changing the order of the selected alternatives count as a different outcome?",
    "reuse": "May the same alternative be used in more than one position, or must every selection be different?",
}
# Each resolution establishes only one of the two mutually exclusive rule values.
RESOLUTIONS = {
    "order": ("Order matters and repetition is allowed. Changing the sequence counts separately. "
              "Identical entries can occupy multiple positions.",
              "Order does not matter and repetition is allowed. Permuting the same entries counts once. "
              "Identical entries can occupy multiple positions."),
    "reuse": ("Order matters and repetition is allowed. Each position independently selects from the entire original set.",
              "Order matters and repetition is prohibited. After each choice, remove that entry from the available set."),
}


SELECTED = ContextVar("anpm_resolved_count_rule", default=None)


def resolve_reply(pending, reply):
    """Carry the full user reply into a repaired question; only an unqualified choice binds typed ports."""
    if not pending:
        return None, None
    source,binding=pending
    role=binding["rule"]
    if role=="position_correspondence":
        from moc_count_correspondence import reply as correspondence_reply
        return correspondence_reply(source,binding,reply)
    if role=="distinct_classes":
        from moc_count_equivalence import reply as class_reply
        return class_reply(source,binding,reply)
    value=reply.strip()
    key=value.casefold().rstrip(".!").strip()
    options={"1":0,"yes":0,"2":1,"no":1}
    index=options.get(key)
    if index is None:
        for side, (label, verified) in enumerate(zip(OPTION_LABELS[role],RESOLUTIONS[role])):
            whole = {label.casefold(),verified.casefold().rstrip(".!")}
            agreement = "yes" if side==0 else "no"
            if key in whole or (key.startswith(agreement+",") and key.split(",",1)[1].strip() in whole):
                index=side
                break
    if index is None:
        labels=(*OPTION_LABELS[role],*RESOLUTIONS[role])
        starts_option=any(key.startswith(label.casefold().rstrip(".!")+" ") for label in labels)
        if len(value)>240 or "?" in value or not (re.match(r"^(yes|no)\b",key) or starts_option):
            return None,None
        resolution=value
    else:
        resolution=RESOLUTIONS[role][index]
    resolved=repaired_prompt(source,binding["clause_index"],resolution)
    if resolved and index==0:
        return resolved,dict(prompt=resolved,source=source,choices=binding.get("choices"),slots=binding.get("slots"),
                             source_contract=binding.get("contract_id"))
    return resolved,None


def numerical_handoff(prompt,store,run,stage,admission):
    selected=SELECTED.get()
    if not selected or selected["prompt"]!=prompt or not selected.get("source_contract"):
        return False
    from moc_native_counting import apply_serve, lib as _cnt_lib, store_is_native_ready, take_json, to_json_bytes
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        req = {"prompt": prompt, "selected": selected}
        rc = _cnt_lib().anpm_count_numerical_handoff(
            str(store.path).encode("utf-8"), to_json_bytes(req), _C.byref(out)
        )
        if rc == 0:
            return False
        if rc == 1 and out.value:
            apply_serve(take_json(out), run, stage, admission)
            return True
    if selected.get("rule")=="position_correspondence":
        from moc_count_correspondence import lookup as port_lookup, missing
        current=port_lookup(store,selected["source"])
        if (not current or (current["contract_id"],current["choices"],current["slots"]) !=
               (selected["source_contract"],selected["choices"],selected["slots"])):
            return False
        if not selected.get("confirmed"):
            return missing(current,run,stage,admission)
    elif selected.get("rule")=="distinct_classes":
        from moc_count_equivalence import lookup as class_lookup
        current=class_lookup(store,selected["source"])
        if (not current or current["contract_id"]!=selected["source_contract"] or current["slots"]!=selected["slots"]
                or not 1<=selected["choices"]<=current["choices"]):
            return False
    else:
        current=lookup(store,selected["source"])
        if not current or (current["contract_id"],current["choices"],current["slots"]) != (
                selected["source_contract"],selected["choices"],selected["slots"]):
            return False
    c,s=selected["choices"],selected["slots"]
    from moc_repeated_choices import handle as count
    canonical=(f"A code has {s} positions and {c} symbols. Symbols can repeat. "
               "Every position must be filled. How many codes are possible?")
    if not count(canonical,store,run,stage,admission):
        return False
    run["clarified_count"]={"source_contract":selected["source_contract"],"choices":c,"slots":s,
                            "target_contract":run["contract_id"]}
    stage("clarified_count","Use the independently admitted ordered-count graph","ok",run["clarified_count"])
    return True


def frame(prompt):
    source = _frame(prompt) if isinstance(prompt,str) and len(prompt) <= 600 else None
    if not source:
        return None
    tokens, signature = source
    cardinals = [t for t in tokens if t.value is not None]
    if len(cardinals) != 2 or any(not 2 <= t.value <= 16 for t in cardinals):
        return None
    contract = {**signature, "operation":"ask_count_rule", "policy":FORMAT}
    return contract, cardinals


def results(role, choices, slots):
    return (choices**slots, comb(choices+slots-1,slots) if role == "order" else perm(choices,slots))


def sentences(text):
    # Use exact source offsets, including punctuation. A teacher-selected index
    # avoids losing evidence when it paraphrases or removes Markdown from a quotation.
    return [(m.start(),m.end(),m.group().strip()) for m in re.finditer(r"[^.!?\n]+[.!?]*",text)
            if m.group().strip()]


def rule_clauses(prompt):
    return [row for row in sentences(prompt) if not row[2].endswith("?") and not number_spans(row[2])]


def repaired_prompt(prompt, clause_index, statement):
    clauses=rule_clauses(prompt)
    if not 0 <= clause_index < len(clauses):
        return None
    start,end,_=clauses[clause_index]
    return (prompt[:start].rstrip()+" "+statement+" "+prompt[end:].lstrip()).strip()


def lookup(store, prompt):
    parts = frame(prompt)
    if not parts:
        return None
    contract, nums = parts
    row = store.lookup_execution(contract)
    if not row or len(row.get("program", ())) != 2 or row["program"][0] != FORMAT:
        return None
    try:
        index, field, state, clause_index = bytes.fromhex(row["program"][1])
    except (ValueError,TypeError):
        return None
    if index > 1 or field >= len(CHOICES) or state >= len(STATES):
        return None
    role = CHOICES[field]
    c,s = nums[index].value, nums[1-index].value
    if len(set(results(role,c,s))) != 2 or clause_index >= len(rule_clauses(prompt)):
        return None
    left,right=OPTION_LABELS[role]
    answer=f"{QUESTIONS[role]} Reply 1 ({left}) or 2 ({right})."
    return dict(contract=contract, contract_id=contract_id(contract), rule=role, state=STATES[state],
                choices=c, slots=s, clause_index=clause_index, program=row["program"], answer=answer)


def handle(prompt, store, run, stage, admission):
    from moc_native_counting import apply_serve, lib as _cnt_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _cnt_lib().anpm_count_clarification_serve(
            str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out)
        )
        if rc == 0:
            return False
        if rc == 1 and out.value:
            apply_serve(take_json(out), run, stage, admission)
            return True
    bound = lookup(store,prompt)
    if not bound:
        from moc_count_equivalence import handle as ask_classes
        from moc_count_correspondence import handle as ask_correspondence
        return ask_classes(prompt,store,run,stage,admission) or ask_correspondence(prompt,store,run,stage,admission)
    run.update(route="moc", route_kind="anpm_clarification", execution_route="ANPM clarification",
               variant="learned_count_clarification", accepted=True, answer=bound["answer"],
               program=bound["program"], prompt_rows=0, decode_rows=0,
               clarification_binding={k:v for k,v in bound.items() if k not in ("program","contract","answer")})
    admission("hit","Load the verified counting clarification","ok",contract=bound["contract"],
              reason=bound["state"], rule=bound["rule"])
    stage("clarify_count","Ask for the rule that changes the count","ok",run["clarification_binding"])
    stage("native","Inkling inference","skipped",{"execution":"Verified clarification"})
    return True


def visible_assignments(prompt, answer):
    parts = frame(prompt)
    if not parts or not isinstance(answer,str) or len(answer)>8000:
        return []
    nums = parts[1]
    seen = {int(v) for v in re.findall(r"(?<![0-9.])[0-9]{1,20}(?![0-9]|\.[0-9])",answer)}
    eligible = []
    for index in (0,1):
        c,s = nums[index].value, nums[1-index].value
        for role in CHOICES:
            pair = results(role,c,s)
            if c!=s and len(set(pair))==2 and max(pair)>max(c,s) and set(pair)<=seen:
                eligible.append((role,index))
    return eligible


def revisit(store):
    from moc_router_cycle import _revisit_text_reviews, COUNT_CLARIFICATION_REVIEW
    return _revisit_text_reviews(store,COUNT_CLARIFICATION_REVIEW,
        lambda row: len({r for r,_ in visible_assignments(row.get("prompt"),row.get("teacher_answer"))})==1)


def qualify(item, store, guess):
    """Verify which fact needs clarification. This procedure never certifies a numerical answer."""
    from moc_choice_role_teaching import _read_or_ask, _json_schema, visible_count
    q, answer = item.get("prompt",""), item.get("teacher_answer","")
    if (not item.get("teacher_id") or not item.get("store") or not q.rstrip().endswith("?")
            or item.get("image_present") or item.get("teacher_finish") != "eos" or not answer
            or visible_count(answer) is not None):
        return None
    parts = frame(q)
    if not parts or parts[1][0].value == parts[1][1].value:
        return None
    contract, nums = parts
    probes=[]
    def ask(system, user, fields):
        return _read_or_ask(item,[{"role":"system","content":system},{"role":"user","content":user}],
            _json_schema(fields),probes)["structured"]
    text={"type":"string"}
    integer={"type":"integer"}
    candidate = visible_assignments(q,answer)
    kinds = {kind for kind,_ in candidate}
    if len(kinds) != 1:
        return None
    role = kinds.pop()
    indices = [index for _,index in candidate]
    definition=("whether reversing two different selections creates a new outcome" if role=="order"
                else "whether the same alternative can appear in more than one position")
    src=rule_clauses(q)
    visible=[line.strip() for line in answer.splitlines() if line.strip()]
    if not 1<=len(src)<=24 or not 1<=len(visible)<=40:
        return None
    import json
    material={"question":q,"answer":answer,"candidate_rule":definition,
              "source_clauses":[v[2] for v in src],"answer_lines":visible}
    verdict=ask("Verify whether the listed rule is the sole missing or contradictory requirement. For a fully "
               "determined request, a different uncertainty or additional constraints return none. Identify one "
               "source clause specifying this uncertainty. Replacing only that clause with an explicit decision "
               "must resolve the question and preserve all other facts. Identify one answer line discussing the "
               "two possibilities or the ambiguity. Use zero-based array indices; -1 if unavailable.",
               json.dumps(material),{"state":{"type":"string","enum":["none",*STATES]},
                                    "clause_index":integer,"answer_line":integer})
    ci,ai=verdict["clause_index"],verdict["answer_line"]
    if verdict["state"] not in STATES or not 0<=ci<len(src) or not 0<=ai<len(visible):
        return None
    judge={**verdict,"source_evidence":src[ci][2],"answer_evidence":visible[ai]}
    judge["rule"]=role
    review=dict(proposed_domain=guess,rules=[],quantity_probes=probes,scope_clarification=judge)
    # The actual foreground answer is the source of the two totals. A number
    # mentioned inside an equation (e.g. an upper binomial argument) is not a total.
    totals=ask("Read the two alternative final totals from the supplied teacher answer. Do not recompute them. "
               "For the tested rule, first give the total when order matters (order question) or when reuse "
               "is allowed (reuse question), then the other expressly stated total. Use -1 for an absent total.",
               "Rule: "+definition+"\nAnswer: "+answer,{"first":integer,"second":integer})
    pair=totals["first"],totals["second"]
    matching=[i for i in indices if results(role,nums[i].value,nums[1-i].value)==pair]
    if len(matching)!=1:
        return {**review,"decision":"withheld","reason":"The stated alternative totals do not identify a unique operand assignment."}
    index=matching[0]
    c,s=nums[index].value,nums[1-index].value
    judge.update(choices=c,slots=s,source_totals=list(pair))
    # Keep the witness small enough for independent inspection and different from the source.
    cs,ss=(3,2) if (c,s)!=(3,2) else (4,3)
    changed=q
    for n,value in sorted(zip(nums,([cs,ss] if index==0 else [ss,cs])),key=lambda p:-p[0].start):
        changed=changed[:n.start]+str(value)+changed[n.end:]
    counter=ask("Review the entire source after a change in quantities. Is the outcome count still "
                "undetermined or contradictory specifically because of the rule under test? Return false "
                "for a definite number, an unrelated issue or a contradictory numerical magnitude.",
                "Rule under test: "+definition+"\n"+changed, {"undetermined":{"type":"boolean"}})
    if not counter["undetermined"]:
        return {**review,"decision":"withheld","reason":"Changing the quantities removed the uncertainty."}
    if role=="order":
        first=list(range(ss))
        second=[first[1],first[0],*first[2:]]
        observed_examples=[first,second]
        expected=[first!=second, sorted(first)!=sorted(second)]
        question="Are the two supplied selections counted as distinct outcomes?"
    else:
        first=[0,0,*range(1,ss-1)]
        observed_examples=[first]
        expected=[all(0<=v<cs for v in first), len(set(first))==len(first)]
        question="Is the supplied selection a permitted outcome?"
    if expected != [True,False]:
        raise ValueError("The local witness did not distinguish the two rule resolutions.")
    judge.update(qualification="clarification-only",witness=observed_examples,
                 witness_choices=cs,witness_slots=ss,witness_expected=expected)
    for resolution,wanted in zip(RESOLUTIONS[role],expected):
        repaired=repaired_prompt(changed,ci,resolution)
        if not repaired:
            return {**review,"decision":"withheld","reason":"The selected source clause could not be grounded."}
        verdict=ask("Apply the clarified rules to the supplied concrete selections. "
                    "Integers inside selections are names for distinct available alternatives. Do not compute the total.",
                    json.dumps({"problem":repaired,"selections":observed_examples,"question":question}),
                    {"yes":{"type":"boolean"}})
        if verdict["yes"] is not wanted:
            return {**review,"decision":"withheld","reason":"Inkling and the local membership witness disagreed on a resolved rule."}
    program=[FORMAT,bytes((index,CHOICES.index(role),STATES.index(judge["state"]),ci)).hex()]
    prior=store.lookup_execution(contract)
    if prior and prior.get("program") != program:
        return {**review,"decision":"withheld","reason":"Prior source qualification assigns a different rule."}
    from hashlib import sha256
    evidence=dict(teacher_request_id=item["teacher_id"],teacher_answer_sha256=sha256(answer.encode()).hexdigest(),
                  proof="Literal alternative totals, source-grounded rule and a changed-input concrete membership contrast.",
                  rule=role, state=judge["state"],native_checks=[p["id"] for p in probes])
    store.admit(contract,program,evidence)
    return {**review,"decision":"verified" if prior else "admitted","contract_id":contract_id(contract),
            "reason":"The source totals and the two changed-input witness decisions verified the question to ask."}

