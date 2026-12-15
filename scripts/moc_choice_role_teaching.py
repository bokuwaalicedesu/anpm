"""Ground an existing counting graph's operand positions in a completed teacher observation."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

from moc_repeated_choices import CONTRACT, conclusion, graph
from moc_scalar_relation import independent_receipt

# The conjunction is list syntax; the names on either side come exclusively from the source.
EITHER = re.compile(r"\b([A-Za-z]{2,24})\s+or\s+([A-Za-z]{2,24})\b", re.I | re.ASCII)


def visible_count(text):
    if not isinstance(text,str):
        return None
    val = conclusion(text)
    # A terse unqualified numeric answer with a noun phrase, and no further claim.
    if val is None and len(text) <= 110:
        m = re.fullmatch(r"\s*(?:\*\*)?(\d{1,24})(?:\*\*)?(?:\s+[A-Za-z -]+)?[.!]?\s*",text)
        if m and not re.search(r"\b(if|maybe|or|approximately|assuming|unless)\b",text,re.I):
            return int(m[1])
    return val


def options(prompt):
    from moc_choice_role_forms import number_spans
    counts = [x for x in number_spans(prompt) if 1 <= x["value"] <= 32]
    lists = []
    for m in EITHER.finditer(prompt):
        a,b = m.group(1,2)
        if a.lower() != b.lower():
            lists.append(dict(start=m.start(),end=m.end(),text=m[0],value=2,
                              kind="enumeration",items=[a,b]))
    return counts, lists


def compatible(item):
    prompt=item.get("prompt","")
    if item.get("image_present") or not 12<=len(prompt)<=600:
        return False
    n=visible_count(item.get("teacher_answer",""))
    if n is None or n < 2:
        return False
    nums, lists = options(prompt)
    return len(nums)<=10 and len(lists)<=3 and any(
        c["start"]!=s["start"] and 1<=s["value"]<=16 and c["value"]>=2 and c["value"]**s["value"]==n
        for s in nums for c in nums+lists)


def replace_span(text, span, n):
    return text[:span["start"]]+str(n)+text[span["end"]:]


def arithmetic_count(c,s):
    # Exhaustive at small scale; the same product follows by induction for large counts.
    if pow(c,s)>4096:
        return pow(c,s)
    return sum(1 for _ in product(range(c),repeat=s))


class UnfinishedRoleProbe(ValueError):
    """Both budgets ended before the verifier obtained a structured decision."""


def complete_worker_probe(packet):
    from moc_connected_teacher import IncompleteStructuredResponse, request_teacher
    schema = packet.get("schema")
    budget = packet["budget"]
    incomplete = []
    try:
        reply = request_teacher(packet["messages"], max_tokens=budget, response_schema=schema)
    except IncompleteStructuredResponse as error:
        if not schema or error.receipt.get("finish_reason") not in ("limit", "length", "max_tokens", "eos", "stop"):
            raise
        incomplete.append({**error.receipt, "budget":budget})
        try:
            reply = request_teacher(packet["messages"], max_tokens=2*budget, response_schema=schema)
        except IncompleteStructuredResponse as retry:
            incomplete.append({**retry.receipt, "budget":2*budget})
            return {"qualification_incomplete":True,"incomplete_attempts":incomplete}
    kept = {k:reply[k] for k in ("id","teacher_adapter","teacher_identity","teacher_provider","answer",
            "structured","finish_reason","prompt_rows","decode_rows","elapsed_ms","usage") if k in reply}
    if incomplete:
        kept["incomplete_attempts"] = incomplete
    return kept


def _json_schema(properties):
    return dict(type="object",properties=properties,required=list(properties),additionalProperties=False)


def _read_or_ask(item, messages, schema, cache):
    from moc_ram import ensure_dir
    from moc_router_cycle import _watched_call,_save,FOLDER
    from moc_ram_guard import require_headroom
    packet={"messages":messages,"schema":schema,"budget":440}
    digest=sha256(json.dumps(packet,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    teacher_id=item["teacher_id"]
    key=teacher_id if re.fullmatch(r"[a-f0-9]{32,64}",teacher_id) else sha256(teacher_id.encode()).hexdigest()
    root=Path(item["store"])/FOLDER/"role-probes"/key
    file=root/(digest+".json")
    if file.is_file():
        receipt=json.loads(file.read_bytes())
        if receipt["request"]!=packet:
            raise ValueError("Choice-role receipt does not belong to this question.")
    else:
        data=_watched_call("--role-probe-stdin",packet,require_headroom,180)
        if data.get("qualification_incomplete"):
            ensure_dir(root)
            _save(file.with_suffix(".incomplete"),{**data,"request":packet})
            raise UnfinishedRoleProbe("The structured role probe did not complete within either budget.")
        if not independent_receipt(data,item,[]):
            raise ValueError("Choice-role supervision requires an independent completed teacher receipt.")
        receipt={**data,"request":packet}
        ensure_dir(root)
        _save(file,receipt)
    if not independent_receipt(receipt,item,cache):
        raise ValueError("Wrong teacher identity or repeated qualification call.")
    cache.append(receipt)
    return receipt


def _ask_count(item,question,cache):
    # The actual answer is unrestricted by a suggested graph, exponent, or menu of numbers.
    messages=[{"role":"system","content":"Solve the complete quoted word problem. Return an integer count when "
               "the result is uniquely determined. Set determined false for contradictory or missing information. "
               "Supply the number of complete outcomes in count. Distinguish all requested outputs."},
              {"role":"user","content":question}]
    schema=_json_schema({"determined":{"type":"boolean"},"count":{"type":"integer"}})
    row=_read_or_ask(item,messages,schema,cache)
    value=row["structured"]
    return value["count"] if value["determined"] else None


EXTRACT = _json_schema({
    "position_phrase":{"type":"string"}, "positions":{"type":"integer"},
    "alternatives_phrase":{"type":"string"}, "alternatives":{"type":"integer"},
    "ordered":{"type":"boolean"},"all_filled":{"type":"boolean"},
    "independent_with_reuse":{"type":"boolean"},"asks_count":{"type":"boolean"}})


def source_roles(item, question, cache):
    return _read_or_ask(item, [
        {"role":"system","content":"Read the problem and extract the facts as stated. positions is how many locations "
         "are filled in one complete outcome. alternatives is how many distinct possibilities each location admits. "
         "Quote a short literal substring for each containing the count or the explicit list of alternatives. "
         "Mark ordered when changing the position of occupants can distinguish outcomes. An explicit sequence, "
         "or distinguishable locations, also establishes order. Mark all_filled when every location has an occupant. "
         "Mark independent_with_reuse when each location can pick from the entire same set, even after an earlier pick. "
         "Mark asks_count only for the number of complete possibilities. Set false for missing or contradictory facts. "
         "When a final amendment supersedes a condition, apply that amendment."},
        {"role":"user","content":question}], EXTRACT, cache)["structured"]


def _ground(prompt, quote, value, candidates):
    compatible=[s for s in candidates if s["value"]==value]
    if not isinstance(quote,str) or not quote.strip() or len(quote)>len(prompt): return None
    quote=quote.strip().casefold()
    starts=[m.start() for m in re.finditer(re.escape(quote),prompt.casefold())]
    hits=[s for s in compatible if any(i<=s["start"] and s["end"]<=i+len(quote) for i in starts)]
    return hits[0] if len(hits)==1 else None


def repair_source_quote(item,question,role,value,options,cache):
    available=[span for span in options if span["value"]==value]
    if not available:
        return None
    examples=[{"substring":span["text"],"context":question[max(0,span["start"]-14):span["end"]+17]}
              for span in available]
    messages=[{"role":"system","content":"Your previous extraction identified the amount but the quoted words "
               "did not locate it. Read the complete problem again. Copy a literal contiguous phrase which "
               "contains the actual reported count or list AND identifies its role. Use an empty string if the "
               "reported amount for that role is unjustified. Do not simply name an object or a direction."},
              {"role":"user","content":json.dumps({"problem":question,"role":role,"reported_amount":value,
                                                   "source_occurrences":examples})}]
    new=_read_or_ask(item,messages,_json_schema({"literal":{"type":"string"}}),cache)["structured"]["literal"]
    return _ground(question,new,value,available)


def _affected_scope(item, question, cache):
    schema=_json_schema({"ordered_distinctions":{"type":"boolean"},"may_reuse_freely":{"type":"boolean"}})
    return _read_or_ask(item,[
        {"role":"system","content":"Interpret the amended problem. The amendment overrides any earlier statement it "
         "contradicts. State whether swapping positions still distinguishes outcomes, and whether a choice made at "
         "one position is always available again at later positions. Report what the rules allow, even if the "
         "specific numbers would make one rule irrelevant to this particular example."},
        {"role":"user","content":question}],schema,cache)["structured"]


def dependencies(item,source,c,s,cache):
    """Only accept a teacher-quoted secondary cardinal that independently fixes the same role."""
    roles={"choices":c,"slots":s}
    found={}
    for role,span in roles.items():
        if span.get("kind")=="enumeration":
            continue
        masked=source[:span["start"]]+"[unknown count]"+source[span["end"]:]
        messages=[{"role":"system","content":"One number in a user question has been erased. Look for a DIFFERENT "
            "explicit numerical expression that by itself still specifies exactly the erased quantity. A word "
            "implying some particular cardinality can count. Ordinary plural or singular inflection, position "
            "order, which alternative was used, and the words representing one occupant per position do not "
            "establish the total number of places or alternatives. If the remaining text forces no exact "
            "number for the erased role, return 0 and an empty quotation. Otherwise quote the exact other words "
            "and state the number those particular words require."},
            {"role":"user","content":json.dumps({"erased_role":("total ordered positions" if role=="slots" else
                        "how many different alternatives at one position"),"text":masked})}]
        res=_read_or_ask(item,messages,_json_schema({"literal":{"type":"string"},"implied_number":{"type":"integer"}}),cache)["structured"]
        quote=res["literal"].strip()
        if quote and "[unknown" not in quote and quote.casefold() in masked.casefold() and res["implied_number"]==span["value"]:
            found[role]={"quote":quote,"teacher_id":cache[-1]["id"],"value":res["implied_number"]}
    return found


def _decomposed(item, question, c, s, cache):
    messages=[{"role":"system","content":"Solve the given complete problem independently. Extract the number of "
               "alternatives at one location, the number of positions, and the final number of outcomes. "
               "Check the arithmetic. Use false if the conditions are contradictory or do not specify the count."},
              {"role":"user","content":question}]
    schema=_json_schema({"determined":{"type":"boolean"},"alternatives":{"type":"integer"},
                         "positions":{"type":"integer"},"total":{"type":"integer"}})
    val=_read_or_ask(item,messages,schema,cache)["structured"]
    return val["determined"] and (val["alternatives"],val["positions"],val["total"])==(c,s,arithmetic_count(c,s))


def teach(item,store,guess,nominate):
    if not compatible(item):
        return None
    existing=store.lookup_execution(CONTRACT)
    if not existing or not existing.get("numeric_qualified") or existing.get("graph")!=graph():
        return None
    from moc_choice_role_forms import admit_form
    question=item["prompt"]
    cache=[]
    checks=[]
    decision=dict(proposed_domain=guess,rules=[],quantity_probes=cache,role_checks=checks)
    def reject(reason):
        return {**decision,"decision":"withheld","reason":reason}
    facts=source_roles(item,question,cache)
    decision["source_facts"]=facts
    if not all(facts[x] for x in ("ordered","all_filled","independent_with_reuse","asks_count")):
        return reject("Source-grounded teacher facts do not establish every required scope condition.")
    nums,lists=options(question)
    c=_ground(question,facts["alternatives_phrase"],facts["alternatives"],nums+lists)
    s=_ground(question,facts["position_phrase"],facts["positions"],nums)
    if c is None:
        c=repair_source_quote(item,question,"alternatives available at one position",facts["alternatives"],nums+lists,cache)
    if s is None:
        s=repair_source_quote(item,question,"number of positions filled in one outcome",facts["positions"],nums,cache)
    if not c or not s or c["start"]==s["start"] or arithmetic_count(c["value"],s["value"])!=visible_count(item["teacher_answer"]):
        return reject("The teacher's operand values, literal source quotations and visible result do not agree.")
    if item.get("role_target") and item["role_target"]!={"choices":c["value"],"positions":s["value"]}:
        return reject("The teacher-authored variant changed the source's role alignment.")
    decision["scope_counterexamples"]=[]
    for amendment,flag in (
        ("Count unordered selections instead. Rearranging the same selected occupants never creates a distinct result.",
         "ordered_distinctions"),
        ("An alternative used earlier cannot be selected again, even when another position needs an occupant.",
         "may_reuse_freely")):
        counter=question+"\nFinal amendment to the rules: "+amendment
        verdict=_affected_scope(item,counter,cache)
        decision["scope_counterexamples"].append({"condition":flag,"observed":verdict,"id":cache[-1]["id"]})
        if verdict[flag]:
            return reject("The teacher retained a permission explicitly withdrawn by a scope contrast.")
    deps=dependencies(item,question,c,s,cache)
    decision["secondary_cardinal_references"]=deps
    fixed=list(deps)
    if c.get("kind")=="enumeration" and "choices" not in fixed:
        fixed.append("choices")
    requalified={}
    for role,span,other in (("choices",c,s),("slots",s,c)):
        if role in fixed:
            continue
        values=[x for x in (3,4,2,5,6,7) if x!=span["value"]]
        recovered=[]
        needed=2
        for n in values[:3]:
            changed=replace_span(question,span,n)
            cv,sv=(n,other["value"]) if role=="choices" else (other["value"],n)
            expected=arithmetic_count(cv,sv)
            actual=_ask_count(item,changed,cache)
            check=dict(role=role,value=n,changed=changed,expected=expected,observed=actual,teacher_id=cache[-1]["id"])
            checks.append(check)
            if actual!=expected:
                if recovered or not _decomposed(item,changed,cv,sv,cache):
                    fixed.append(role)
                    break
                check=dict(role=role,value=n,changed=changed,expected=expected,observed=expected,teacher_id=cache[-1]["id"],
                           correction_of=check["teacher_id"])
                checks.append(check)
                needed=3
                recovered.append(check)
            elif recovered:
                if not _decomposed(item,changed,cv,sv,cache):
                    fixed.append(role)
                    break
                recovered.append(dict(role=role,value=n,expected=expected,observed=expected,teacher_id=cache[-1]["id"]))
            if len({x["value"] for x in checks if x["role"]==role and x["observed"]==x["expected"]})>=needed:
                break
        if len(recovered)>=2 and role not in fixed:
            all_proven={q["value"]:q for q in checks if q["role"]==role and q["expected"]==q["observed"]}
            all_proven.update({q["value"]:q for q in recovered})
            requalified[role]=list(all_proven.values())
    verified=[q for q in checks if q["role"] not in fixed and q["observed"]==q["expected"]]
    if len(verified)<2:
        return reject("No numerical operand passed two independent source-preserving interventions.")
    evidence=dict(teacher_request_id=item["teacher_id"],proof="Source spans, teacher scope contrast and independent changed-input counts.",
                  fixed_roles=fixed,dependent_roles=list(deps),requalified_values=requalified,interventions=[q["teacher_id"] for q in verified],
                  review_id=item["id"],source_answer_sha256=sha256(item["teacher_answer"].encode()).hexdigest())
    if requalified:
        from moc_choice_role_forms import lookup_form
        if not lookup_form(store,question):
            evidence["fixed_roles"]=list(dict.fromkeys([*fixed,*requalified]))
    record=admit_form(store,question,c,s,evidence)
    if requalified and not item.get("curriculum"):
        record,decision["variable_role_review"]=qualify_variable_roles(store,item,c,s,requalified,checks,
                                          decision["scope_counterexamples"],cache,evidence,record)
    if not item.get("role_parent") and not item.get("curriculum"):
        decision["authored_alternative"]=request_alternative(item,c["value"],s["value"],store)
    return {**decision,"decision":record["decision"],"role_form":record,"fixed_roles":fixed,
            "source_roles":{"choices":c,"slots":s},"reason":"Teacher-grounded operand positions passed the source, scope contrast and changed-input checks."}


def request_alternative(item, c, s, store):
    """Acquire one independently answered paraphrase. Its own worker must qualify it."""
    from moc_router_cycle import _enqueue
    observations=[]
    target={"choices":c,"positions":s}
    question=_read_or_ask(item,[
        {"role":"system","content":"Write one natural new English counting question with substantially different "
         "wording from the example. Preserve the specified two quantities and all the original independent "
         "position constraints. Change how the facts and question are phrased. Include the conditions in the new "
         "question so it is self-contained. Do not give any answer or discuss this instruction."},
        {"role":"user","content":json.dumps({"example":item["prompt"],"quantities":target})}
    ],_json_schema({"question":{"type":"string"}}),observations)
    text=question["structured"]["question"].strip()
    if not 12<=len(text)<=600 or text.casefold()==item["prompt"].casefold():
        return dict(decision="withheld",reason="The alternative lacked a distinct bounded question.",
                    observations=observations)
    number=_ask_count(item,text,observations)
    if number!=arithmetic_count(c,s):
        return dict(decision="withheld",reason="The independently solved alternative changed the source count.",
                    observations=observations)
    native=observations[-1]
    candidate={k:item[k] for k in ("reference","default_zone","teacher_provider","teacher_adapter","teacher_identity") if k in item}
    candidate.update(kind="request",execution_status="teacher",curriculum=True,image_present=False,prompt=text,
                     teacher_answer=str(number),teacher_finish="eos",teacher_id=native["id"],request_id=native["id"],
                     variant="teacher_authored_choice_language",prompt_positions=native.get("prompt_rows"),
                     decode_positions=native.get("decode_rows"),admission={},bindings={},concept={},
                     reason="Independent solved example proposed by the teacher.",role_parent=item["id"],
                     role_author=question["id"],role_target=target)
    if "usage" in native:
        candidate["usage"]=native["usage"]
    queued=_enqueue(store,candidate,kick=False)
    return dict(decision=queued["decision"],id=queued.get("id"),observations=observations)


def recover_validated_values(store, row):
    """Reconcile every paid, correctly solved intervention for a previously corrected pinned dimension."""
    from moc_choice_role_forms import admit_form
    old=row.get("role_form") or {}
    previous=old.get("requalified") or []
    if not previous or row.get("decision") not in {"admitted","verified"}:
        return None
    roles=row.get("source_roles") or {}
    if set(roles)!={"choices","slots"} or not compatible(row):
        return None
    c,s=roles["choices"],roles["slots"]
    if arithmetic_count(c["value"],s["value"])!=visible_count(row["teacher_answer"]):
        return None
    receipts={p.get("id"):p for p in row.get("quantity_probes",[])}
    values={}
    for role in {x[0] for x in previous}:
        if role not in roles or role in (row.get("secondary_cardinal_references") or {}):
            continue
        valid={}
        for check in row.get("role_checks",[]):
            n=check.get("value")
            if check.get("role")!=role or type(n)!=int or not 1<=n<=(32 if role=="choices" else 16):
                continue
            changed=replace_span(row["prompt"],roles[role],n)
            cv,sv=(n,s["value"]) if role=="choices" else (c["value"],n)
            oracle=arithmetic_count(cv,sv)
            proof=receipts.get(check.get("teacher_id")) or {}
            if not independent_receipt(proof,row,[]) or check.get("observed")!=oracle or check.get("expected")!=oracle:
                continue
            messages=(proof.get("request") or {}).get("messages") or []
            if not messages or messages[-1]!={"role":"user","content":changed}:
                continue
            answer=proof.get("structured")
            if answer not in ({"count":oracle,"determined":True},
                              {"determined":True,"alternatives":cv,"positions":sv,"total":oracle}):
                continue
            valid[n]=dict(value=n,expected=oracle,observed=oracle,teacher_id=proof["id"])
        extra=set(valid)-{v for name,v in previous if name==role}
        if extra and len(valid)>=2:
            values[role]=list(valid.values())
    if not values:
        return None
    proof={"teacher_request_id":row["teacher_id"],"proof":"Offline verification of original input, native changed questions, "
           "role-specific answers and complete successful intervention set.","fixed_roles":row["fixed_roles"],
           "dependent_roles":list(row.get("secondary_cardinal_references") or {}),
           "source_review":row["id"],"requalified_values":values}
    return admit_form(store,row["prompt"],c,s,proof)


def variable_role_proof(item, role, c, s, checks, value_proofs, contrasts, cache):
    """Opt into bounded parameter transfer only after separate symbolic and numerical confirmation."""
    from moc_context_links import contract_id
    from moc_choice_role_forms import number_spans
    nums=number_spans(item["prompt"])
    if {x["start"] for x in nums}!={c["start"],s["start"]} or len(nums)!=2:
        return {}, "Additional numerical spans require their own agreement checks."
    spans={"choices":c,"slots":s}
    tests={x["value"]:x for x in value_proofs if x.get("expected")==x.get("observed")}
    if len(tests)<3 or len({x["teacher_id"] for x in tests.values()})!=len(tests):
        return {}, "Three independently solved changed values are required."
    rules=[x for x in contrasts if x.get("observed",{}).get(x.get("condition")) is False]
    if {x["condition"] for x in rules}!={"ordered_distinctions","may_reuse_freely"}:
        return {}, "The original scope contrasts are incomplete."
    span=spans[role]
    target=next(n for n in (3,4,2,5,6,7,8,9) if n not in tests and n!=span["value"])
    fact={"question":item["prompt"],"marked_numeral":span["text"],"marked_role":role,
          "position_count":s["value"],"alternatives_per_position":c["value"]}
    message=[{"role":"system","content":"Interpret a numerical statement in the quoted problem. Copy the entire "
      "literal clause containing the marked numeral that specifies its role. If the marked numeral alone is "
      "replaced by a positive integer M, state whether the problem still describes uniform independent assignments "
      "for any M without changing the other number. Give the number of outcomes algebraically using M, the other "
      "number, and ^ for exponentiation. Report any OTHER bound on that parameter stated by this specific problem "
      "from other words; write NONE if there is none. Do not impose physical assumptions."},
      {"role":"user","content":json.dumps(fact)}]
    schema=_json_schema({"source_clause":{"type":"string"},"independent_parameter":{"type":"boolean"},
                         "outcome_expression":{"type":"string"},"other_source_bound":{"type":"string"}})
    raw=_read_or_ask(item,message,schema,cache)
    q=raw["structured"]; clause=q["source_clause"].strip()
    pos=item["prompt"].casefold().find(clause.casefold()) if clause else -1
    symbolic=q["outcome_expression"].replace(" ","").replace("**","^").replace("(","").replace(")","").lower()
    expected=f"m^{s['value']}" if role=="choices" else f"{c['value']}^m"
    if not(q["independent_parameter"] and q["other_source_bound"].strip().upper()=="NONE"
           and pos>=0 and pos<=span["start"] and span["end"]<=pos+len(clause) and symbolic==expected):
        return {}, "The teacher did not independently specify a source-grounded unbounded parameter and its algebra."
    cv,sv=(target,s["value"]) if role=="choices" else (c["value"],target)
    if not _decomposed(item,replace_span(item["prompt"],span,target),cv,sv,cache):
        return {}, "Held-back magnitude or role binding disagreed with independent arithmetic."
    calculated=arithmetic_count(cv,sv)
    tests[target]=dict(value=target,expected=calculated,observed=calculated,teacher_id=cache[-1]["id"])
    return dict(target_contract_id=contract_id(CONTRACT),source_choices=c["value"],source_slots=s["value"],
                source_clause=clause,symbolic_request_id=raw["id"],source_independent=True,no_secondary_dependency=True,
                contrasts=[x["id"] for x in rules],witnesses=list(tests.values()),heldback_value=target), "verified"


def qualify_variable_roles(store,item,c,s,requalified,checks,contrasts,cache,evidence,record):
    from moc_choice_role_forms import admit_form
    permissions={}
    results={}
    for role,proofs in requalified.items():
        if role in evidence.get("dependent_roles",[]):
            continue
        proof,reason=variable_role_proof(item,role,c,s,checks,proofs,contrasts,cache)
        results[role]={"reason":reason}
        if not proof:
            continue
        proof["source_form_id"]=record["contract_id"]
        permissions[role]=proof
        results[role]["proof"]=proof
    if permissions:
        record=admit_form(store,item["prompt"],c,s,{**evidence,"variable_roles":permissions})
    return record,results


def recover_symbolic_scope(store,row):
    """Evaluate the role itself after an earlier corrected numerical witness."""
    record=row.get("role_form") or {}
    names={key for key,n in record.get("requalified",[])}
    if row.get("curriculum") or not names or not row.get("scope_counterexamples") or not compatible(row):
        return None
    probes={x.get("id"):x for x in row.get("quantity_probes",())}
    roles=row["source_roles"]
    values={}
    for role in names-set(row.get("secondary_cardinal_references") or {}):
        valid={}
        for x in row.get("role_checks",[]):
            if x["role"]!=role or x["expected"]!=x["observed"]:
                continue
            native=probes.get(x["teacher_id"])
            if not native or not independent_receipt(native,row,[]):
                continue
            text=replace_span(row["prompt"],roles[role],x["value"])
            if native["request"]["messages"][-1]!={"role":"user","content":text}:
                continue
            result=native["structured"]
            if result.get("determined") is not True or result.get("count",result.get("total"))!=x["expected"]:
                continue
            valid[x["value"]]=x
        if len(valid)>=3:
            values[role]=list(valid.values())
    if not values:
        return None
    item={**row,"store":str(store.path)}
    ev={"teacher_request_id":row["teacher_id"],"proof":"Independent symbolic and held-back scope qualification.",
        "fixed_roles":row["fixed_roles"],"dependent_roles":list(row.get("secondary_cardinal_references") or {}),
        "requalified_values":values,"review_id":row["id"]}
    cache=[]
    record,reasons=qualify_variable_roles(store,item,roles["choices"],roles["slots"],values,row["role_checks"],
                                        row["scope_counterexamples"],cache,ev,record)
    return {"review_id":row["id"],"record":record,"results":reasons,"probes":cache}
