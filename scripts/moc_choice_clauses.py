"""Verified single-clause transformations for one admitted ordered-choice task family."""
from hashlib import sha256
from itertools import product
import json
import re

from moc_choice_role_forms import _tokens, number_spans
from moc_context_links import contract_id, remember
from moc_ram import encode
from moc_repeated_choices import CONTRACT, Dimensions, bind, conclusion, graph

VERSION = "choice-clause-equivalence-v1"
FORMAT = "verified-choice-clauses.v1"
C, S = 128, 129


def split(prompt):
    if not isinstance(prompt,str) or len(prompt)>900:
        return []
    return [m for m in re.split(r"(?<=[.?!])\s+",prompt.strip()) if m]


def _clause(text):
    question=text.endswith("?")
    body=text[:-1] if text.endswith((".","?")) else text
    # The token routine accepts numbered passages. A discarded sentinel also
    # lets it encode questions and condition clauses which contain no operands.
    tokens=_tokens("0 "+body)
    if not 1<len(tokens)<=200:
        return None
    return sha256(encode([question,[t.key for t in tokens[1:]]])).digest(),number_spans(body)


def _contract(parts):
    tail=_clause(parts[-1])
    if not tail:
        return None
    return {"domain":"basic_math", "operation":"choice_clause_family", "policy":VERSION,
            "required_tail":tail[0].hex(), "clauses":len(parts)}


def source_shape(prompt):
    """Select a request whose dimension statement, conditions and question can be separated."""
    parts=split(prompt)
    if len(parts)!=3 or not parts[-1].endswith("?") or any(p.endswith("?") for p in parts[:-1]):
        return None
    dims=bind(prompt)
    if not dims or dims.choices==dims.slots or not all(_clause(p) for p in parts):
        return None
    numbers = [n["value"] for n in number_spans(parts[0])]
    if sorted(numbers)!=sorted((dims.choices,dims.slots)) or any(number_spans(s) for s in parts[1:]):
        return None
    return parts,dims


def _substitute(prompt, dims, c, s):
    spans=number_spans(prompt)
    if sorted(v["value"] for v in spans)!=sorted((dims.choices,dims.slots)):
        return None
    for n in reversed(spans):
        value=c if n["value"]==dims.choices else s
        prompt=prompt[:n["start"]]+str(value)+prompt[n["end"]:]
    return prompt


def compile_family(parts, dims, alternatives):
    body=bytearray([len(parts)])
    for i,base in enumerate(parts):
        variants=[base,alternatives[i]] if i in alternatives else [base]
        body.append(len(variants))
        ports=None
        seen=set()
        for text in variants:
            signature=_clause(text)
            if not signature:
                raise ValueError("Invalid clause text")
            digest,counts=signature
            if digest in seen:
                raise ValueError("A copied clause adds no learned alternative")
            seen.add(digest)
            tags=bytes(C if n["value"]==dims.choices else S if n["value"]==dims.slots else n["value"] for n in counts)
            if ports is not None and sorted(tags)!=ports:
                raise ValueError("The replacement changed a numerical port")
            ports=sorted(tags)
            body.extend(digest);body.append(len(tags));body.extend(tags)
    return bytes(body)


def bind_family(store,prompt):
    parts=split(prompt)
    if len(parts)!=3 or not parts[-1].endswith("?") or not number_spans(prompt):
        return None
    contract=_contract(parts)
    if not contract:
        return None
    row=store.lookup_execution(contract)
    if not row:
        return None
    program=row.get("program",())
    if len(program)!=2 or program[0]!=FORMAT or not isinstance(program[1],str):
        return None
    try:
        blob=bytes.fromhex(program[1])
    except ValueError:
        return None
    if not blob or blob[0]!=len(parts) or len(blob)>1800:
        return None
    cursor=1
    roles={}
    steps=[]
    start=0
    for index,part in enumerate(parts):
        sig=_clause(part)
        if not sig or cursor>=len(blob):
            return None
        actual,spans=sig
        count=blob[cursor]
        cursor+=1
        if count not in (1,2):
            return None
        match=None
        for j in range(count):
            if cursor+33>len(blob):
                return None
            digest=blob[cursor:cursor+32]
            length=blob[cursor+32]
            tags=blob[cursor+33:cursor+33+length]
            cursor+=33+length
            if cursor>len(blob):
                return None
            if actual==digest and length==len(spans):
                if match is not None:
                    return None
                match=j,tags
        if match is None:
            return None
        j,tags=match
        offset=prompt.index(part,start)
        start=offset+len(part)
        for tag,n in zip(tags,spans):
            if tag in (C,S):
                name="choices" if tag==C else "slots"
                if name in roles:
                    return None
                roles[name]={"kind":"count","source":n["text"],"start":offset+n["start"],
                             "end":offset+n["end"],"value":n["value"]}
            elif tag!=n["value"]:
                return None
        steps.append({"clause":index,"variant":j,"clause_id":actual.hex(),
                      "function":("operands","applicability","requested result")[index]})
    if cursor!=len(blob) or roles.keys()!={"choices","slots"}:
        return None
    try:
        dims=Dimensions(roles["choices"]["value"],roles["slots"]["value"])
    except ValueError:
        return None
    return dims,{"kind":"learned_choice_clauses","rule_id":contract_id(contract),
                 "target_contract_id":contract_id(CONTRACT),"operation":CONTRACT["operation"],
                 "clauses":steps,**roles}


def enqueue_seed(store,item):
    from moc_router_cycle import _enqueue
    if not source_shape(item.get("prompt")):
        return None
    keys=("kind","execution_status","curriculum","prompt","reference","default_zone","image_present","admission",
          "reason","bindings","variant","concept","request_id","teacher_id","teacher_adapter","teacher_provider",
          "teacher_answer","teacher_finish","prompt_positions","decode_positions","usage","teacher_identity")
    copy={k:item[k] for k in keys if k in item}
    copy.update(kind="request",review_of=item.get("review_of",item["id"]),
                review_key=VERSION+"/"+item.get("review_of",item["id"]))
    return _enqueue(store,copy,kick=False)


def teach(item,store):
    from moc_choice_role_teaching import _read_or_ask, _json_schema
    frame=source_shape(item.get("prompt"))
    probes=[]
    checks=[]
    decision={"proposed_domain":"basic_math","rules":[],"quantity_probes":probes,"clause_checks":checks}
    def withheld(reason):
        return {**decision,"decision":"withheld","reason":reason}
    if not frame or item.get("teacher_finish")!="eos":
        return withheld("The source lacks a separable dimension statement, applicability clause and final question.")
    parts,dims=frame
    record=store.lookup_execution(CONTRACT)
    if (not record or not record.get("numeric_qualified") or record.get("graph")!=graph()
            or conclusion(item.get("teacher_answer",""))!=dims.choices**dims.slots):
        return withheld("The source and independently admitted arithmetic must agree.")
    contract=_contract(parts)
    def ask(system,user,fields):
        return _read_or_ask(item,[{"role":"system","content":system},{"role":"user","content":user}],
                            _json_schema({k:{"type":v} for k,v in fields.items()}),probes)["structured"]
    alternatives={}
    for i in (0,1):
        old=parts[i]
        r=ask("You are a copy editor. Restate the supplied statement using a new sentence structure and different opening words. A verbatim quotation is incorrect. Keep its meaning and all quantities. Output your NEW sentence only.",
              json.dumps({"statement":old,"edit":"Use a different opening subject or verb. Rewrite."}),{"replacement":"string"})
        alt=r["replacement"].strip()
        if not 12<=len(alt)<=350 or len(split(alt))!=1 or alt.endswith("?") or not _clause(alt) or _clause(alt)[0]==_clause(old)[0]:
            return withheld("The teacher did not produce a distinct complete declarative clause.")
        verdict=ask("Assess the two statements in this context with the rest fixed. Do they say exactly the same substantive thing in BOTH directions, including the identities of entities and how they are related? Mark false if any constraint is newly added, missing, ambiguous or inverted. Rewording alone is fine.",
                    json.dumps({"original":old,"replacement":alt}),
                    {"same_facts":"boolean","same_referents":"boolean","same_constraints":"boolean"})
        if not all(x is True for x in verdict.values()):
            return withheld("The equivalence check found changed facts, entities or conditions.")
        temporary=parts[:]
        temporary[i]=alt
        for c,s in ((3,2),(2,4)):
            changed=_substitute(" ".join(temporary),dims,c,s)
            if changed is None:
                return withheld("A replacement lost a numerical port or introduced an extra quantity.")
            actual=ask("Compute the number the user requested. Record how many choices there are per position, the number of positions, and the number of possible outcomes.",
                       changed,{"choices_per_position":"integer","positions":"integer","number_of_outcomes":"integer"})
            expected=sum(1 for _ in product(range(c),repeat=s))
            checks.append({"slot":i,"expected_ports":[c,s],"expected":expected,"observed":actual,"id":probes[-1]["id"]})
            if (actual["choices_per_position"],actual["positions"],actual["number_of_outcomes"])!=(c,s,expected):
                return withheld("A single replacement failed role alignment or independent enumeration.")
        alternatives[i]=alt
    try:
        code=compile_family(parts,dims,alternatives)
    except ValueError as exc:
        return withheld(str(exc))
    program=[FORMAT,code.hex()]
    prior=store.lookup_execution(contract)
    if prior and prior.get("program")!=program:
        return withheld("The same question anchor identifies more than one clause family.")
    proof={"teacher_request_id":item["teacher_id"],"proof":"Two verified bidirectional clause transformations and independently enumerated changed inputs.",
           "source":parts,"alternatives":alternatives,"checks":checks,"native_probes":[p["id"] for p in probes]}
    store.admit(contract,program,proof)
    remember(store.path,contract,"qualified_clause_ports",CONTRACT,"ChoiceRoleBindings","OrderedChoiceInputs")
    return {**decision,"decision":"verified" if prior else "admitted","reason":proof["proof"],
            "clause_contract_id":contract_id(contract),"alternatives":alternatives,"clause_program_bytes":len(code)}
