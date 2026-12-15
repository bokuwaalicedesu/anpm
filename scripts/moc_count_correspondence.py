"""Teacher-grounded clarifications linking output positions to the objects receiving choices."""
import re
from hashlib import sha256

from moc_choice_role_forms import number_spans
from moc_context_links import contract_id

VERSION="count-port-correspondence.v1"
RULE="position_correspondence"


def contract(q,slot):
    mask=q[:slot["start"]]+" {alternatives} "+q[slot["end"]:]
    return {"domain":"counting_clarification","operation":RULE,"policy":VERSION,
            "source":sha256(" ".join(mask.casefold().split()).encode()).hexdigest()}


def lookup(store,prompt):
    if not 30<=len(prompt)<=650:
        return None
    matches=[]
    for n in number_spans(prompt):
        if not 2<=n["value"]<=32:
            continue
        k=contract(prompt,n)
        p=(store.lookup_execution(k) or {}).get("program",())
        if len(p)!=5 or p[0]!=VERSION:continue
        try: s=int(p[1])
        except (TypeError,ValueError):continue
        if not 2<=s<=16:continue
        matches.append(dict(rule=RULE, source=prompt, contract_id=contract_id(k), choices=n["value"],
                            slots=s, carrier=p[2], field=p[3], question=p[4]))
    return matches[0] if len(matches)==1 else None


def handle(prompt,store,run,stage,admission):
    b=lookup(store,prompt)
    if not b:return False
    run.update(answer=b["question"]+" Reply yes or no.",route="moc",route_kind="anpm_clarification",
               execution_route="ANPM clarification",variant="learned_count_clarification",accepted=True,
               clarification_binding=b,prompt_rows=0,decode_rows=0)
    admission("hit","Load the verified question about the output positions","ok",contract=b["contract_id"])
    stage("clarify_count","Ask whether the two sets of positions correspond","ok",b)
    return True


def reply(source,b,text):
    token=text.strip().lower().rstrip(".!")
    if token not in ("yes","no"):return None,None
    yes=token=="yes"
    resolved=source+"\n"+b["question"]+" "+token.capitalize()+"."
    return resolved,dict(prompt=resolved,source=source,choices=b["choices"],slots=b["slots"],
                         rule=RULE,source_contract=b["contract_id"],confirmed=yes)


def missing(b,run,stage,admission):
    answer=f"How do the {b['carrier']} determine the {b['field']}, and which choices can each position take?"
    run.update(answer=answer,route="moc",route_kind="anpm_clarification",execution_route="ANPM clarification",
               variant="unbound_count_positions",accepted=True,prompt_rows=0,decode_rows=0)
    admission("hit","The user declined the proposed relationship","ok",contract=b["contract_id"])
    stage("clarify_count","The output positions still need a binding","ok",b)
    return True


def teach(store,item,row):
    from moc_count_scope_teacher import _messages
    from moc_choice_role_teaching import _json_schema,_read_or_ask
    from moc_repeated_choices import CONTRACT,graph
    executable=store.lookup_execution(CONTRACT) or {}
    if not executable.get("numeric_qualified") or executable.get("graph")!=graph():
        return {"decision":"withheld","reason":"Missing verified numerical graph."}
    q=item["prompt"]
    audit=row.get("referent_audit",{}).get("assignment",{})
    span=row.get("spans",{}).get("choices")
    if (row.get("prompt")!=q or not span or row.get("fixed",{}).get("choices",True)
            or audit.get("complete_without_another_choice") is not False):
        return {"decision":"withheld","reason":"No reviewed independent variable and missing relationship."}
    a=row["annotation"];c,s=a["choices"],a["slots"]
    cache=[]
    text={"type":"string"};flag={"type":"boolean"};integer={"type":"integer"}
    def ask(sys,body,schema):
        rr=_read_or_ask(item,_messages(sys,body),_json_schema(schema),cache)
        return rr["structured"]
    def result(decision,reason):
        return dict(decision=decision,reason=reason,native=[{k:r.get(k) for k in
                    ("id","request","structured","prompt_rows","decode_rows","elapsed_ms")} for r in cache])
    roles=ask("From the independent annotation below, extract the plural head noun of each: carriers from assigned_things and fields from requested_fields. For each, copy ONLY its plural "
              "noun, exactly from the source. Does the text explicitly state that one assigned thing corresponds to one "
              "output position? Distinguish an inferred relationship from one actually stated.",q+"\nassigned_things: "+audit["assigned_things"]+"\nrequested_fields: "+audit["requested_fields"],
              dict(carriers=text,fields=text,explicit_one_to_one=flag))
    carrier,field=roles["carriers"].strip(),roles["fields"].strip()
    if (roles["explicit_one_to_one"] or carrier.casefold()==field.casefold() or
            carrier.casefold() not in audit["assigned_things"].casefold() or
            field.casefold() not in audit["requested_fields"].casefold() or not all(
            re.fullmatch(r"[A-Za-z][A-Za-z -]{0,30}",n) and re.search(r"\b"+re.escape(n)+r"\b",q,re.I)
            for n in (carrier,field))):
        return result("withheld","A missing correspondence could not be grounded in different source nouns.")
    yes=f"The {carrier} correspond one-to-one to the {field}. The setting of each determines its own position and there are no further choices."
    no=f"The {carrier} are unrelated to the {field}. No information is available about possible values of the {field}."
    # The affirmative reading must produce the graph's value on the source and
    # on an unseen alternative count. The negative reading must be unresolved.
    k=next(n for n in (5,3,4) if n!=c and n!=s)
    altered=q[:span["start"]]+str(k)+q[span["end"]:]
    for body,extra,guess in ((q,yes,c**s),(altered,yes,k**s),(q,no,-1)):
        result_=ask("Solve the problem under the appended clarification. Give the number of distinct final outputs, "
                    "or -1 if the data do not determine the number.",body+"\nClarification: "+extra,{"count":integer})
        if result_["count"]==guess:
            continue
        if guess!=-1:
            return result("withheld","The changed count disagreed with the independent graph.")
        # Exhibit two possible negative worlds in which carrier choices have
        # no effect on the output. A bare assertion of ambiguity is insufficient.
        for n in (2,3):
            independent=(no+f" For this example each of the {field} instead independently records "
                         f"one of {n} possible values on its own; other selections do not appear in the final result.")
            rr=ask("Use the following clarification to count the possible final outputs in this hypothetical world. "
                   "Count only the recorded values in their numbered positions.",q+"\nClarification: "+independent,{"count":integer})
            if rr["count"]!=n**s:
                return result("withheld","The counterexamples did not establish the missing output binding.")
    question=f"Do the {carrier} correspond one-to-one to the {field}, with each choice determining its own field?"
    key=contract(q,span);p=[VERSION,str(s),carrier,field,question]
    old=store.lookup_execution(key)
    if old and old.get("program")!=p:return result("withheld","An earlier relationship disagrees.")
    if not old:store.admit(key,p,dict(teacher_request_id=cache[0]["id"],native_checks=[r["id"] for r in cache],
                    proof="Two positive operand settings and a negative role intervention independently verified."))
    return result("verified" if old else "admitted","Verified both assignments and the missing correspondence.")
