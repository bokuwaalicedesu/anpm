"""Interpret finite, named alternatives inside a quantified question about a complete output."""
import re
from itertools import product
from moc_count_meaning import stem
from moc_choice_role_forms import number_spans
from moc_repeated_choices import Dimensions


def build(rows,change,relations,selection):
    outcome={};unit={};order={};operators={};question={};asks=set()
    for row in rows:
        if not row.get("qualified"):continue
        a=row["annotation"];src=row["label_id"];names=row.get("names",{})
        noun=names.get("outcomes_noun","")
        if noun and len(noun.split())==1:outcome[stem(noun)]=src
        head=names.get("slots_noun","")
        if len(head.split())==1:unit[stem(head)]=src
        # In an attested comparative statement, retain the verb applying to
        # order, the affected noun, and the two-place relation, independently.
        for m in re.finditer(r"\b(\w+)\s+(?:the|their|its)\s+(\w+)\s+(\w+)\s+(?:the|an?|their)\s+(\w+)",a["ordered_evidence"],re.I):
            act,target,effect,result=map(stem,m.groups())
            if result==stem(noun):order[target]=src;operators[act]=src
        goal=a.get("total_count_evidence","").strip().lower().rstrip("?.! ")
        endpoint=re.search(r"\b(?:can|could|may) (?:[a-z]+ ){1,4}([a-z]+)$",goal)
        if endpoint:question[stem(endpoint[1])]=src
        phrase=re.search(r"\b(how many)\b",goal)
        if phrase:asks.add(phrase[1])
    return dict(outcomes=outcome,slots=unit,ordering=order,perturb=operators,
                produced=change.get("cause",{}),effect=relations.get("different",{}),
                permit=relations.get("permit",{}),repeat=relations.get("repeat",{}),select=dict(selection),
                question=question,asks=sorted(asks))


def match(model,prompt):
    if not 35<=len(prompt)<=550 or not prompt.strip().endswith("?"):return None
    # A conditional question defines the objects being counted. The
    # antecedent must be fully parsed as affirmative premises, in any order.
    clauses=re.split(r"\bif\b",prompt.strip()[:-1],flags=re.I)
    if len(clauses)!=2:return None
    prefix,body=clauses
    forms=[re.escape(x) for x in model.get("asks",[])]
    if not forms:return None
    q=re.match(r"(?:"+("|".join(forms))+r")\s+",prefix.lstrip(),re.I)
    if not q:return None
    payload=prefix.lstrip()[q.end():].strip()
    nums=number_spans(payload)
    if len(nums)!=1 or nums[0]["start"]!=0 or not 1<=nums[0]['value']<=16:return None
    count=nums[0]['value']
    # Hyphenated length is a relation between the unit and the output noun.
    tail=payload[nums[0]["end"]:]
    terms=re.fullmatch(r"\s*-\s*([a-z]+)\s+([a-z]+)\s+(?:can|could|may)\s+(?:an? |the )?([a-z]+)\s+([a-z]+)",tail,re.I)
    if not terms:return None
    raw_unit,raw_out,actor,verb=terms.groups();out=stem(raw_out);unit=stem(raw_unit)
    if out not in model['outcomes'] or stem(verb) not in model['question'] or unit==out:return None
    # Reject added conditions within the request clause, including a
    # quantified or conditional actor. Only a single bare referential noun.
    from moc_count_meaning import concrete_words,GENERIC,POLARITY
    if stem(actor) not in concrete_words()['concrete'] or stem(actor) in GENERIC|POLARITY:return None
    parts=[x.strip() for x in re.split(r"\s*(?:[,;]\s*(?:and\s+)?|\band\b)\s*",body,flags=re.I) if x.strip()]
    if len(parts)!=3:return None
    proofs={};size=None
    for part in parts:
        t=[stem(w) for w in re.findall(r"[a-z]+",part,re.I)]
        if re.search(r"[^A-Za-z\s]",part):return None
        if t and t[0] in ("each","every"):
            # The source must explicitly assign every unit one value from
            # the same named list. Preserve label case and distinctness.
            m=re.fullmatch(r"(?:each|every)\s+([a-z]+)\s+(?:is|was)\s+([a-z]+)\s+(?:from|as)\s+([A-Z])\s+or\s+([A-Z])",part)
            if (not m or stem(m[1])!=unit or stem(m[2]) not in model["select"] or m[3]==m[4]
                    or "assignment" in proofs):return None
            size=2;proofs["assignment"]={"verb":m[2],"labels":[m[3],m[4]],"evidence":model["select"][stem(m[2])]}
        elif (len(t)==3 and t[0] in model["repeat"] and t[1]=="be" and t[2] in model["permit"]):
            if "reuse" in proofs:return None
            proofs["reuse"]={"event":t[0],"operator":t[2],"evidence":model["repeat"][t[0]]+model["permit"][t[2]]}
        else:
            # A change in a particular argument produces a distinguishable
            # value of the actual requested type. Keep the exact direction:
            # a change *of output* does not imply a different order.
            w=[u for u in t if u not in ("a","an","the","their","it")]
            if (len(w)!=5 or w[0] not in model["perturb"] or w[1] not in model["ordering"]
                or w[2] not in model["produced"] or w[3] not in model["effect"] or w[4]!=out or "order" in proofs):
                return None
            proofs["order"]={"argument":w[1],"output_type":out,"evidence":[model["perturb"][w[0]],*model["produced"][w[2]],*model["effect"][w[3]]]}
    if set(proofs)!={"assignment","reuse","order"}:return None
    return Dimensions(size,count),dict(kind="teacher_certified_finite_assignment",scope="whole conditional query",clauses=proofs)


VERSION="count-finite-assignment.v1"
def key():
    return {"domain":"basic_math","operation":"interpret_finite_assignment","policy":VERSION}


from functools import lru_cache
@lru_cache(maxsize=2)
def stored(encoded):
    from base64 import b85decode
    import zlib,json
    d=zlib.decompressobj()
    blob=d.decompress(b85decode(encoded.encode()),100_000)
    if not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError("Corrupt finite assignment checkpoint")
    return json.loads(blob)


def lookup(store,prompt):
    if not isinstance(prompt,str) or "-" not in prompt or not re.search(r"\bif\b",prompt,re.I):return None
    p=(store.lookup_execution(key()) or {}).get("program",())
    if len(p)!=2 or p[0]!=VERSION:return None
    report=match(stored(p[1]),prompt)
    if report:
        from moc_context_links import contract_id
        from moc_repeated_choices import CONTRACT
        report[1].update(rule_id=contract_id(key()),target_contract_id=contract_id(CONTRACT))
    return report


def admit(store,model,rows,negative):
    import json,zlib
    from base64 import b85encode
    from moc_repeated_choices import CONTRACT,graph
    row=store.lookup_execution(CONTRACT) or {}
    if not row.get("numeric_qualified") or row.get("graph")!=graph():
        return {"decision":"withheld","reason":"No certified ordered-power graph."}
    needed=("permit","produced","repeat","effect","perturb","outcomes","ordering","question","select")
    if any(not model.get(k) for k in needed):return {"decision":"withheld","reason":"Missing operator evidence."}
    for r in [*rows,*negative]:
        out=match(model,r["prompt"])
        if not out:continue
        a=r.get("annotation",{})
        if not r.get("qualified") or (out[0].choices,out[0].slots)!=(a.get("choices"),a.get("slots")):
            return {"decision":"withheld","reason":"A source or scope boundary regressed."}
    packed=zlib.compress(json.dumps(model,sort_keys=True,separators=(",",":")).encode(),9)
    program=[VERSION,b85encode(packed).decode()]
    prev=store.lookup_execution(key())
    if prev and prev.get("program")!=program:
        return {"decision":"withheld","reason":"Existing finite relation dictionary must be retained."}
    if not prev:
        ids=sorted({n for k in ("permit","produced","repeat","effect") for ss in model[k].values() for n in ss})
        store.admit(key(),program,dict(teacher_request_id=ids[0],native_checks=ids,
                         proof="Grounded order, equality, repetition, and selection predicates with complete clause coverage."))
    return {"decision":"verified" if prev else "admitted","packed_bytes":len(packed)}
