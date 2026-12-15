"""Learn when distinguishable alternatives are fewer than the physical objects available."""
from hashlib import sha256
import re

from moc_context_links import contract_id

VERSION = "observed-classes.v1"


def key(prompt):
    text = " ".join(prompt.casefold().split())
    return {"domain":"counting_clarification","operation":"count_distinguishable_classes",
            "policy":VERSION,"source":sha256(text.encode()).hexdigest()}


def lookup(store, prompt):
    if not 15 <= len(prompt) <= 650:
        return None
    contract=key(prompt)
    row=store.lookup_execution(contract)
    if not row:
        return None
    program=row.get("program", ())
    if len(program)!=5 or program[0]!=VERSION:
        return None
    try:
        maximum, slots=bytes.fromhex(program[1])
    except (TypeError,ValueError):
        return None
    if not 3<=maximum<=32 or not 2<=slots<=16:
        return None
    return dict(rule="distinct_classes", contract_id=contract_id(contract), choices=maximum,
                slots=slots, objects=program[2], attribute=program[3], question=program[4])


def handle(prompt, store, run, stage, admission):
    bound=lookup(store,prompt)
    if not bound:
        return False
    question=(f"If two {bound['objects']} have the same {bound['attribute']}, should they count as one choice? "
              f"Reply with the number of distinguishable choices (1–{bound['choices']}).")
    from moc_count_clarification import SELECTED
    pending=SELECTED.get() or {}
    if pending.get("prompt")==prompt and "invalid_class_count" in pending:
        question=(f"{pending['invalid_class_count']} is outside the possible range of 1–{bound['choices']}. "
                  f"How many distinguishable choices should I use?")
    run.update(route="moc",route_kind="anpm_clarification",execution_route="ANPM clarification",
               accepted=True, variant="learned_count_clarification", answer=question,
               clarification_binding=bound, prompt_rows=0, decode_rows=0)
    admission("hit","Load the verified distinction between objects and classes","ok",receipt_contract_id=bound["contract_id"])
    stage("clarify_count","Ask how outcomes are distinguished","ok",bound)
    return True


def reply(source,binding,text):
    from moc_choice_role_forms import number_spans
    value=text.strip().casefold().rstrip(".!").strip()
    tokens=number_spans(value)
    if len(tokens)!=1:
        return None,None
    token=tokens[0]
    # A value, optionally followed by the exact property name. Additional clauses
    # may change the task and must go back through ordinary message routing.
    tail=value[token["end"]:].strip()
    name=binding["attribute"].casefold()
    if token["start"] or tail not in {"",name,name+"s","distinct "+name,"distinct "+name+"s"}:
        return None,None
    n=token["value"]
    if not 1<=n<=binding["choices"]:
        return source,dict(prompt=source,invalid_class_count=n)
    resolved=source+f" Count outputs using {n} distinguishable choices."
    return resolved,dict(prompt=resolved, source=source, choices=n, slots=binding["slots"],
                         rule=binding["rule"], source_contract=binding["contract_id"])


def teach(store,item):
    from moc_choice_role_teaching import _read_or_ask, _json_schema
    from moc_count_scope_teacher import _messages
    from moc_repeated_choices import CONTRACT,graph
    existing=store.lookup_execution(CONTRACT)
    if not existing or existing.get("graph")!=graph() or not existing.get("numeric_qualified"):
        return {"decision":"withheld","reason":"No qualified counting graph."}
    q=item["prompt"]
    receipts=[]
    integer={"type":"integer"}
    text={"type":"string"}
    def ask(instruction, problem, schema):
        result=_read_or_ask(item,_messages(instruction,problem),_json_schema(schema),receipts)
        return result["structured"]
    proposal=ask("Read this counting problem. Identify a potential ambiguity ONLY if physically different objects could have the same observable property, and the result may depend on which distinction is intended. Give physical_count and number_of_positions, zero when inapplicable. Copy objects and property exactly as noun words from the text. Write a short question asking which outcomes count and how many distinct property values are available; omit any guessed answer. Leave all fields empty or zero if inapplicable.",
                 q,dict(physical_count=integer,number_of_positions=integer,objects=text,property=text,question=text))
    max_c,s=proposal["physical_count"],proposal["number_of_positions"]
    def result(decision,reason):
        return dict(decision=decision,reason=reason,proposal=proposal,
                    native=[{k:r.get(k) for k in ("id","request","structured","prompt_rows","decode_rows","elapsed_ms")} for r in receipts])
    obj,attr=proposal["objects"].strip(),proposal["property"].strip()
    question=proposal["question"].strip()
    if (not 3<=max_c<=32 or not 2<=s<=16 or not 12<=len(question)<=240 or not question.endswith("?")
            or not all(re.fullmatch(r"[a-zA-Z -]{2,40}",x) and re.search(r"\b"+re.escape(x)+r"\b",q,re.I) for x in (obj,attr))
            or obj.casefold()==attr.casefold()):
        return result("withheld","The teacher could not ground both distinctions in the source.")
    readings=ask("Judge the original wording literally. Are there at least two possible worlds satisfying ALL the original statements, one where all physical options have distinguishable property values and another where exactly two share a value? Can each position independently use any available option, with order significant, all places filled and no other restrictions? Answer false if either reading conflicts with stated facts or these are not the outcomes being counted.",
                q,dict(all_unique_possible={"type":"boolean"},one_pair_shared_possible={"type":"boolean"},
                       full_ordered_product={"type":"boolean"}))
    if not all(readings.values()):
        return result("withheld","The teacher rejected one of the required interpretations.")
    for name,n in (("each physical option is distinguishable by its observable property",max_c),
                   ("exactly two physical options share the same property value and the others are all distinct",max_c-1)):
        witness=ask("Solve the entire problem under the added clarification. Return the count of distinguishable outcomes. Return -1 if any necessary information is missing.",
                    q+"\nClarification: "+name+". Two outcomes count as different exactly when the observed property sequences differ.",
                    {"count":integer})
        if witness["count"]!=n**s:
            # An extensional check settles whether the tutor counted physical
            # identities or merged more than one equivalence class.
            labels=list(range(max_c)) if n==max_c else [0,*range(max_c-1)]
            table=", ".join(f"item {i+1} → label {label}" for i,label in enumerate(labels))
            concrete=ask("Read the original task with a concrete key. Labels are visible; the item's index is hidden. Count different complete sequences a viewer can tell apart. Give the number of distinct labels, the number of positions, and the number of different visible outcomes. Return -1 for missing facts.",
                q+"\nAvailable items and labels: "+table,dict(classes=integer,positions=integer,count=integer))
            if (concrete["classes"],concrete["positions"],concrete["count"])!=(len(set(labels)),s,n**s):
                return result("withheld","The teacher and the executable graph disagreed on a concrete class partition.")
    program=[VERSION,bytes((max_c,s)).hex(),obj,attr,question]
    prior=store.lookup_execution(key(q))
    if prior and prior.get("program")!=program:
        return result("withheld","An earlier verified interpretation conflicts with this proposal.")
    if not prior:
        store.admit(key(q),program,dict(teacher_request_id=receipts[0]["id"],native_checks=[r["id"] for r in receipts],
                            proof="Two source-compatible equivalence partitions gave distinct verified totals."))
    return result("verified" if prior else "admitted","Two distinguishability assumptions change the answer.")
