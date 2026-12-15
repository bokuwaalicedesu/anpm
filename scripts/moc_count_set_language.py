"""Interpret finite mathematical alphabets as sets and widths as typed facts.

All content must be consumed by a grammatical assertion. A numeral naming a
member, the quantifier one, and the arity of a constructor are different types.
"""
import json
import re
import zlib
from base64 import b85encode,b85decode
from functools import lru_cache
from moc_choice_role_forms import number_spans
from moc_count_character_sets import population
from moc_count_math_language import _terms
from moc_context_links import contract_id
from moc_repeated_choices import CONTRACT, Dimensions, graph

VERSION="finite-language-facts.v1"
def key():
    return dict(domain="basic_math",operation="bind_finite_language_facts",policy=VERSION)

def whole(pattern):
    return re.compile(r"(?<![\w#])(?:"+pattern+r")(?![\w#])")

class SetReader:
    def __init__(self,model):
        self.model=model
        main=model["formal"];slots=main["slots"];v=main["vocab"]
        self.names={v["plural"]:k for k,v in main["types"].items()}|{k:k for k in main["types"]}
        self.fixed={w:n for n,v in model["coordinate"].items() for w in (n,v["plural"])}
        self.tags=[
            (whole(_terms(self.fixed)),"F"),(whole(_terms(self.names)),"C"),
            (whole(_terms(slots["alphabet"])),"S"),(whole(_terms(v["length"])),"L"),
            (whole(_terms(set(slots["elem"])|set(main["elements"])|set(model["letters"]),nouns=True)),"E"),
            (whole(_terms(slots["pos"],nouns=True)),"P"),
            (whole(_terms(set(slots["make"])|set(v["auxgoal"]))),"MAKE"),
            (whole(_terms(slots["total"])),"G"),
            (whole(_terms(slots["repeat_noun"],nouns=True)),"REP"),
            (whole(_terms(slots["allow"])),"ALLOW"),
        ]
        self.phrases=whole(_terms(v["permit"]))
        self.numeric=r"(#[0-9]+)"
        n=self.numeric
        self.width=[whole(p) for p in (
            rf"(?:C (?:is |has |of |with |having )?(?:a |the )?L(?: of| equal to| is)? {n})",
            rf"L[- ]{n} C",rf"{n}[- ](?:E|P) C",
            rf"C (?:of|with|having) (?:exactly )?{n} (?:E|P)(?: (?:long|each))?",
            rf"C (?:is |are )?(?:exactly )?{n} E long",
        )]
        self.size=[whole(p) for p in (
            rf"(?:the |an? )?S (?:of |with |containing |having |has |contains |provides )(?:exactly )?{n}(?: (?:distinct |different )?E)?",
            rf"(?:the |an? )?{n}[- ]E S",rf"{n} (?:different |distinct |available )?E",
        )]
        self.reuse=[whole(p) for p in (
            r"(?:free |unrestricted )?REP (?:of (?:the )?E )?(?:(?:is|are|being) )?ALLOW",
            r"(?:with|allowing) REP",r"(?:E|entries|values|coordinates) (?:can|may) (?:be (?:freely )?repeated|REP|recur)(?: freely)?",
            r"(?:any |each |the same )?(?:E|entry|value) (?:may|can) (?:occur|appear|be used) (?:more than once|again)",
            r"(?:you |we |i )?(?:may|can) (?:freely )?REP (?:the |any )?E",
        )]
    def read(self,req):
        if not isinstance(req,str) or len(req)>520 or "__" in req or re.search(r"[#@]",req):return None
        sets=population(req,self.model["notation"])
        system=self.model.get("system",{})
        if system:
            from moc_count_code_domain import set_population
            alternate=set_population(req,system)
            # If two different scopes declare alphabets, preserve the ambiguity.
            if sets and alternate:return None
            if not sets:sets=alternate
        raw_numbers=number_spans(req)
        events=[]
        vals={};widths=[];menus=[];heads=set();proofs=[]
        if sets:
            l,h,members,kind=sets
            events.append((l,h," __list__ "))
            menus.append(dict(value=len(members),source=req[l:h],start=l,end=h,members=members))
            proofs.append(self.model["notation"].get(kind) or system.get("sets",{}).get(kind) or system.get("ranges",{}))
        for num in raw_numbers:
            if sets and sets[0]<=num["start"] and num["end"]<=sets[1]:continue
            token="#"+str(len(vals));vals[token]=num;events.append((num["start"],num["end"],token))
        source=req
        for l,h,token in sorted(events,reverse=True):source=source[:l]+token+source[h:]
        # The cap is on the number of meaningful operands. Literal members and
        # one-per-position quantifiers do not consume an arithmetic operand.
        if len(vals)>8:return None
        s=" ".join(source.lower().replace("‑","-").replace("–","-").split()).replace("__list__","A")
        s=self.phrases.sub("REUSE",s)
        for pat,tag in self.tags:
            def mark(match):
                w=match[0]
                if tag=="C":heads.add(self.names[w])
                elif tag=="F":
                    name=self.fixed[w];heads.add(name)
                    ar=self.model['coordinate'][name]
                    widths.append(dict(value=ar["arity"],source=w,constructor=name))
                    proofs.append(ar["receipts"])
                return tag
            s=pat.sub(mark,s)
        modifiers=system.get("modifiers",{})
        if modifiers:
            def assign(match):
                rule=modifiers[match[1]]
                menus.append(dict(value=len(rule["members"]),source=match[1],members=rule["members"]))
                proofs.append(rule["receipts"])
                return match[2]
            s=re.sub(r"\b("+_terms(modifiers)+r") (C|F)\b",assign,s)
        if len(heads)!=1:return None
        head=next(iter(heads))
        for patterns,target,tag in ((self.width,widths,"W"),(self.size,menus,"A")):
            for pat in patterns:
                s=pat.sub(lambda m:(target.append(vals[m[1]]) or tag),s)
        if not widths or not menus or len({n["value"] for n in widths})!=1 or len({n["value"] for n in menus})!=1:return None
        s=re.sub(r"\bordered (?=[CF]\b)","",s).replace("F","W")
        # Explicitly named set expressions can carry a surface label and article.
        s=re.sub(r"\b(?:(?:the|an?) )?(?:S|E) (?:of |is |are )?A\b","A",s)
        s=re.sub(r"\b(?:(?:the|an?) )?S\s*[:=]\s*A\b","A",s)
        for pat in self.reuse:s=pat.sub("REUSE",s)
        # Clear a numeral only inside a proved distributive scope.
        s=re.sub(r"\b(?:each|every) (?:P|coordinate|entry) (?:can (?:take|use)|takes|uses|is|gets|holds) (?:any )?(#[0-9]+) (?:of|from) (?:the )?A\b",
            lambda m:"ASSIGN" if vals[m[1]]["value"]==1 else m[0],s)
        s=re.sub(r"\b(?:each|every) (?:P|coordinate|entry) (?:can (?:take|use)|takes|uses|gets|holds) (?:any (?:of|from) (?:the )?)?A\b","ASSIGN",s)
        if "#" in s or not re.search(r"\bG\b",s) or s.count("G")!=1:return None
        explicit=bool(re.search(r"\b(?:REUSE|ASSIGN)\b",s)) or bool(modifiers and proofs and menus and menus[0].get("source") in modifiers)
        if not explicit and not sets and not re.search(r"\balphabet\b",req,re.I):return None
        # All the remaining lexical content must have an interpretation.
        # In particular no exception, conditional narrowing, second objective
        # or unbound entity may disappear when a sentence is split.
        s=re.sub(r"(?:\b(?:if|when|where|assuming|with) )?REUSE"," REUSE ",s)
        s=re.sub(r"\b(?:different|distinct|possible) (?=[WC]\b)","",s)
        s=" ".join(s.split())
        verb=r"(?:(?:can|may|could) (?:(?:i|we|one|you) )?MAKE|(?:are|is) (?:there|possible)|exist)"
        prefix=r"(?:(?:we|i|you) (?:can )?MAKE |consider |given |using |use |suppose |assume |there (?:are|is) )?"
        # A sentence may assert a property of the unique output or ask for it.
        questions=[
            rf"G (?:such |different |distinct |possible )?(?:W|C)(?: {verb})?(?: (?:can result|are possible))?",
            rf"G (?:such )?(?:W|C) (?:{verb} )?(?:over|from|with|using|on) A(?: {verb})?",
            rf"(?:over|from|with|using|given) A[, ]+G (?:such )?(?:W|C)(?: {verb})?",
            rf"G (?:are there|are possible|{verb})(?: in (?:all|total))?",
        ]
        facts=[
            rf"{prefix}(?:an? |the )?(?:W|C) (?:is |are )?(?:(?:made|formed|built|drawn|constructed) )?(?:over|from|with|using|on) A",
            rf"{prefix}(?:an? |the )?W",r"(?:using|use|over|from|given) A",r"ASSIGN",r"REUSE",
        ]
        parts=[p.strip(" ,") for p in re.split(r"[.!?;]+|\s*,?\s*\b(?:and )?(?=REUSE\b)|\bREUSE\b\s*,\s*(?=G\b)",s) if p.strip(" ,")]
        if not 1<=len(parts)<=6:return None
        for part in parts:
            patterns=questions if re.search(r"\bG\b",part) else facts
            if not any(re.fullmatch(pattern,part) for pattern in patterns):return None
        try:dims=Dimensions(menus[0]["value"],widths[0]["value"])
        except ValueError:return None
        return dims,dict(kind="typed_finite_language_facts",constructor=head,slots=widths[0],choices=menus[0],
                decoded_facts=parts,proofs=proofs,rule_id=contract_id(key()),target_contract_id=contract_id(CONTRACT))

def _json(payload):
    d=zlib.decompressobj()
    raw=d.decompress(b85decode(payload),150000)
    if not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError("Invalid finite language checkpoint.")
    return json.loads(raw)

@lru_cache(maxsize=2)
def _decode(base,extra,systems=None):
    return SetReader({"formal":_json(base),**_json(extra),"system":_json(systems) if systems else {}})

def system_key():
    return dict(domain="basic_math",operation="resolve_finite_character_set",policy=VERSION)

def lookup(store,prompt):
    from moc_count_math_language import key as generic
    r=(store.lookup_execution(key()) or {}).get("program",())
    if len(r)!=2 or r[0]!=VERSION:return None
    b=(store.lookup_execution(generic()) or {}).get("program",())
    if len(b)!=2:return None
    system=(store.lookup_execution(system_key()) or {}).get("program",())
    return _decode(b[1],r[1],system[1] if len(system)==2 else None).read(prompt)

def teach(store,rows,calibration):
    from moc_count_math_language import key as generic,acquire_examples
    from moc_count_character_sets import acquire,coordinate_types,typed_letters
    from moc_router_cycle import _lock
    if store.lookup_execution(key()):return {"decision":"verified"}
    b=(store.lookup_execution(generic()) or {}).get("program",())
    target=store.lookup_execution(CONTRACT) or {}
    if len(b)!=2 or not target.get("numeric_qualified") or target.get("graph")!=graph():
        return {"decision":"withheld","reason":"No certified vocabulary or numerical target."}
    # An earlier multi-question probe can fail; the independent mark-category
    # intervention can still distinguish a letter from a whole output or a digit.
    acquire_examples(store)
    ext=dict(notation=acquire(store),coordinate=coordinate_types(store),letters=typed_letters(store))
    table=SetReader(dict(formal=_json(b[1]),**ext))
    if not ext["notation"]:return {"decision":"withheld","reason":"No qualified finite set denotations."}
    base_checks=[]
    for marks in ("{M,N}","{0,2,5}","[A, B, S, R]"):
        c=len(marks.strip("[]{}").split(","))
        for n in (2,3,4):
            base_checks.append((f"How many strings of length {n} over {marks} are there?",(c,n)))
            base_checks.append((f"How many sequences of length {n} can I make from {marks} if repetition is allowed?",(c,n)))
    for rec in ext["coordinate"].values():
        base_checks.append((f"How many {rec['plural']} over an alphabet of 5 symbols are possible?",(5,rec["arity"])))
    wrong=[];checked=0
    for q,expect in base_checks:
        out=table.read(q);checked+=1
        if not out or (out[0].choices,out[0].slots)!=expect:wrong.append(q)
        for tail in (" Each entry must differ from the preceding entry."," Some symbols are unavailable."," Can you also name the first one?"," Only count outcomes that start at zero."):
            if table.read(q+tail):wrong.append(q+tail)
            checked+=1
    for r in [*rows,*calibration]:
        q=r["prompt"];got=table.read(q);a=r.get("annotation",{})
        if got and (not r.get("qualified") or (got[0].choices,got[0].slots)!=(a.get("choices"),a.get("slots"))):wrong.append(q)
    if wrong:return {"decision":"withheld","problems":wrong,"checks":checked}
    packed=zlib.compress(json.dumps(ext,separators=(",",":"),sort_keys=True).encode(),9)
    with _lock(store.path/"count-scope-evidence"/"finite-sets-publish.lock"):
        if not store.lookup_execution(key()):
            store.admit(key(),[VERSION,b85encode(packed).decode()],dict(teacher_request_id=next(iter(ext['notation'].values()))[1],
                          proof="Typed set membership, fixed width, unrestricted scope and ordered-product controls."))
    return dict(decision="admitted",bytes=len(packed),checks=checked,calibration=len(rows)+len(calibration),
                coordinates=list(ext["coordinate"]),set_notations=list(ext["notation"]),letter_terms=list(ext["letters"]))

def teach_system(store,rows,calibration):
    from moc_count_math_language import key as generic
    from moc_count_character_sets import number_systems
    from moc_router_cycle import _lock
    if store.lookup_execution(system_key()):return {"decision":"verified"}
    base=(store.lookup_execution(generic()) or {}).get("program",())
    extra=(store.lookup_execution(key()) or {}).get("program",())
    if len(base)!=2 or len(extra)!=2:return {"decision":"withheld","reason":"Missing certified mathematical constructor and set readers."}
    data=number_systems(store)
    packed=zlib.compress(json.dumps(data,separators=(",",":"),sort_keys=True).encode(),9)
    reader=_decode(base[1],extra[1],b85encode(packed).decode())
    right=[];bad=[]
    for adjective,proof in data["modifiers"].items():
        for width in (2,3):
            stem=f"How many {adjective} strings of length {width} are possible"
            for suffix,expect in (("?",(len(proof["members"]),width)),(" if the first and last character must match?",None)):
                q=stem+suffix;found=reader.read(q)
                ok=(found is None) if expect is None else bool(found and (found[0].choices,found[0].slots)==expect)
                (right if ok else bad).append(q)
    for r in [*rows,*calibration]:
        found=reader.read(r["prompt"]);a=r.get("annotation",{})
        if found and (not r.get("qualified") or (found[0].choices,found[0].slots)!=(a.get("choices"),a.get("slots"))):bad.append(r["prompt"])
    if bad or len(right)<4:return {"decision":"withheld","incorrect":bad}
    with _lock(store.path/"count-scope-evidence"/"named-sets.lock"):
        if not store.lookup_execution(system_key()):
            store.admit(system_key(),[VERSION,b85encode(packed).decode()],dict(teacher_request_id=next(iter(data["modifiers"].values()))["receipts"][0],proof="Alphabet enumeration and independent width and restriction interventions"))
    return dict(decision="admitted",bytes=len(packed),checks=len(right),calibration=len(rows)+len(calibration))
