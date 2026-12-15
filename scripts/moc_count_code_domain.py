"""Inkling-qualified finite credential types and their explicit counting conditions."""
from functools import lru_cache
from pathlib import Path
import json
import re
import zlib
from base64 import b85encode, b85decode

from moc_context_links import contract_id
from moc_repeated_choices import CONTRACT, Dimensions, graph
from moc_choice_role_forms import number_spans

VERSION="ordered-code-types.v1"

def acquire(store):
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock,_save
    root=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())
    root.mkdir(exist_ok=True,parents=True)
    with _lock(root/"train.lock"):
        result=root/"verified.json"
        if result.exists():return json.loads(result.read_bytes())
        keys=("first","second","third","fourth")
        author,reply=call(root,"terms","Return four distinct common singular English nouns or acronyms for ordered credentials or identifiers typed one mark at a time. Include both everyday and technical vocabulary; do not give names for an individual key or digit.",
                          "What are such complete credentials called?",obj({k:STRING for k in keys}))
        terms={term.strip().lower() for term in reply.values() if re.fullmatch(r"[a-zA-Z]{2,20}",term.strip())}
        types={}
        for term in sorted(terms):
            sense,reading=call(root,"sense-"+term,"Classify ordinary English word usage. Do these two strings name different values of the specified credential? Is the term itself a conventional name for a complete identifier or secret, rather than a letter, number place, or mark?",f"Word: {term}. Compare the credentials 27 and 72.",obj({"different":{"type":"boolean"},"whole":{"type":"boolean"},"plural":STRING}))
            plural=reading.get("plural","").strip().lower()
            if not(reading["different"] and reading["whole"] and re.fullmatch(r"[a-z]{2,22}",plural)):continue
            receipts=[author,sense]
            for suffix,story,expected in [
                ("permitted","Each of its three places can contain 2 or 7. Digits may repeat freely.",8),
                ("zero","There are two places. The symbols are 0, 2, 7. Any symbol can be used repeatedly. An initial zero is allowed.",9),
                ("forbid-zero","It has two places using 0, 2, 7 with unrestricted repetition. Its first digit cannot be zero.",6),
                ("different","Each of its two places accepts 1, 3 or 7. No digit can appear twice.",6),
                ("uncertain","It has two places using 0 or 4 with repetition allowed. Nobody has specified whether a leading zero is valid, and policies differ.",-1)]:
                rid,ans=call(root,term+"-"+suffix,"Return the number of complete values, or -1 if the text leaves the policy undecided.",
                      f"A {term} is being defined. {story} How many different complete values are possible?",obj({"count":{"type":"integer"}}))
                receipts.append(rid)
                if ans["count"]!=expected:break
            else:types[term]=dict(plural=plural,receipts=receipts)
        sets={}
        for title,term,probes in (("decimal","decimal digits",(("List every one in ascending order with no punctuation.","0123456789"),("Which of 0 and A is a member?","0"))),
                                  ("binary","binary digits",(("List every one in ascending order with no punctuation.","01"),("Which of 1 and 2 is a member?","1")))):
            receipts=[]
            for i,(q,wanted) in enumerate(probes):
                rid,answer=call(root,title+"-set"+str(i),"Return only the requested symbol sequence.",f"Mathematical set: {term}. {q}",obj(dict(symbols=STRING)))
                if answer["symbols"].strip()!=wanted:break
                receipts.append(rid)
            else:sets[term]=dict(members=list(probes[0][1]),receipts=receipts)
        ranges={}
        for join,example in (("through","through"),("to","to"),("dash","–")):
            receipts=[]
            for i,(lo,hi) in enumerate(((2,5),(0,2),(3,4))):
                span=f"{lo} {example} {hi} inclusive" if join=="to" else f"{lo}{example}{hi}" if join=="dash" else f"{lo} through {hi}"
                rid,answer=call(root,"range-"+join+str(i),"Read the stated interval of whole digits. Return all its members in ascending order without punctuation or spaces.",f"The allowed digits are {span}.",obj(dict(symbols=STRING)))
                if answer["symbols"].strip()!="".join(str(x) for x in range(lo,hi+1)):break
                receipts.append(rid)
            else:ranges[join]=receipts
        out=dict(types=types,sets=sets,ranges=ranges)
        _save(result,out)
        return out

def additional_types(store):
    """Elicit types omitted by a generic name list and independently test their counting behavior."""
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock,_save
    root=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())/"named"
    root.mkdir(exist_ok=True,parents=True)
    with _lock(root/"train.lock"):
        path=root/"verified.json"
        if path.exists():return json.loads(path.read_bytes())
        out={}
        for tag,source in (("cash","What three-letter acronym ordinarily names the entire private numerical value entered at a cash machine?"),("gate","What short English noun names the complete combination entered into a keypad door lock? Reply with the unmodified head noun.")):
            ref,data=call(root,tag+"-names","Give the requested term in singular and plural. Return exactly a noun or acronym, without an article.",source,obj(dict(singular=STRING,plural=STRING)))
            term,plural=[data[k].strip().lower() for k in ("singular","plural")]
            if not all(re.fullmatch(r"[a-z]{2,20}",x) for x in (term,plural)):continue
            ids=[ref]
            for i,(scenario,target) in enumerate((
                ("has 3 places, each independently 3 or 5, repeats allowed",8),
                ("has 3 places, each independently 0 or 3, repeats and an initial 0 allowed",8),
                ("has 3 places, each 0 or 3 with repetition allowed, but cannot begin with 0",4),
                ("has 2 places, each 3, 5, or 6, but its digits must be distinct",6),
                ("has 2 places, each 0 or 3, repeats permitted, but whether an initial 0 is permitted is unresolved",-1))):
                rid,data=call(root,tag+"-case"+str(i),"Give one integer total, or -1 if the total is undetermined.",
                      f"A {term} {scenario}. How many such values are possible?",obj({"n":{"type":"integer"}}))
                ids.append(rid)
                if data["n"]!=target:break
            else:out[term]=dict(plural=plural,receipts=ids)
        _save(path,out);return out

def scope_memberships(store):
    """Verify code type through concrete candidate membership under changed policies."""
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock,_save
    root=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())/"membership"
    root.mkdir(exist_ok=True,parents=True)
    with _lock(root/"train.lock"):
        path=root/"verified.json"
        if path.exists():return json.loads(path.read_bytes())
        out={}
        for tag,meaning in (("cash","the three-letter name of the entire secret numerical credential entered at an ATM"),("verification","the unmodified common noun abbreviated by the C in QR code"),("login","the unmodified English noun for the string of letters typed into the secret field of a login dialog")):
            rid,data=call(root,tag+"-term","Supply the single everyday English word or acronym that matches the description in singular and plural forms.",meaning,obj(dict(singular=STRING,plural=STRING)))
            term,plural=[data[k].strip().lower() for k in ("singular","plural")]
            if not all(re.fullmatch(r"[a-z]{2,20}",x) for x in (term,plural)):continue
            receipts=[rid]
            for i,(policy,candidate,expected) in enumerate((
                    ("Digits may repeat, and a leading zero is valid.","02","YES"),
                    ("Digits may repeat. A leading zero is forbidden.","02","NO"),
                    ("Digits may repeat. A leading zero is valid.","22","YES"),
                    ("The two digits must differ. A leading zero is valid.","22","NO"),
                    ("Digits may repeat. People disagree whether a leading zero is valid, and the rule has not been settled.","02","UNKNOWN"),
                    ("Digits may repeat. A leading zero is valid.","207","NO"),
                    ("Digits may repeat. A leading zero is valid.","27","YES"))):
                check,answer=call(root,tag+"-member"+str(i),"Check the proposed credential against the given policy. Answer YES if valid, NO if invalid or UNKNOWN if the supplied information does not determine the result. Preserve leading zeroes.",
                      f"A {term} has exactly two positions. Allowed digits are 0, 2 and 7. {policy} Proposed {term}: '{candidate}'. Is it valid?",obj(dict(verdict={"type":"string","enum":["YES","NO","UNKNOWN"]})))
                receipts.append(check)
                if answer["verdict"]!=expected:break
            else:out[term]=dict(plural=plural,receipts=receipts)
        _save(path,out);return out

def set_population(prompt, knowledge):
    """Return the source offsets and distinct marks of one attested alphabet."""
    candidates=[]
    for term,proof in knowledge.get("sets",{}).items():
        for m in re.finditer(r"\b"+re.escape(term)+r"\b",prompt,re.I):
            candidates.append((m.start(),m.end(),proof["members"],term))
    numerals=number_spans(prompt)
    for lo,hi in zip(numerals,numerals[1:]):
        a,b=lo["value"],hi["value"]
        if not 0<=a<b<=9:continue
        mid=prompt[lo["end"]:hi["start"]].lower().strip();end=hi["end"]
        if mid=="through":join="through"
        elif mid in {"–","-","—"}:join="dash"
        elif mid=="to":
            suffix=re.match(r"\s+inclusive\b",prompt[end:],re.I)
            if not suffix:continue
            join="to";end+=suffix.end()
        else:continue
        if join not in knowledge.get("ranges",{}):continue
        candidates.append((lo["start"],end,[str(i) for i in range(a,b+1)],"inclusive digit interval"))
    return candidates[0] if len(candidates)==1 else None

def _alts(words):
    return "(?:"+"|".join(re.escape(w) for w in sorted(set(words), key=len,reverse=True))+")"

def _forms(seq):
    return {v for s in seq for v in (s,s[:-1] if s.endswith("s") else s+"s") if v}

class CredentialReader:
    """Consume the entire request as a typed length, alphabet, permission and count."""
    def __init__(self, model):
        self.model=model
        self.heads={x:t for t,v in model["types"].items() for x in (t,v["plural"])}
        slot=model["slots"]
        elem=_alts(_forms(set(slot["elem"])|set(model["marks"])))
        place=_alts(_forms(slot["pos"]))
        permit=_alts(slot["allow"])
        repeat=_alts(_forms(slot["repeat_noun"]))
        make=_alts(list(slot["make"])+["be "+w for w in ("made","formed","built","assembled","constructed","generated")])
        self.head=re.compile(r"\b"+_alts(self.heads)+r"\b")
        self.length=tuple(re.compile(p) for p in (
            rf"(?<!\w)(@[0-9]+)[- ]({elem}|{place}) +H\b",
            rf"\bH (?:of |with |has |having )?(?:exact |a |the )?length (?:of |is )?(@[0-9]+)\b",
            rf"\bH (?:has|with|of|uses) (?:exactly )?(@[0-9]+) ({elem}|{place})\b",
            rf"\bH (?:is |are )?(@[0-9]+) ({elem}) long\b",
        ))
        self.permission=re.compile(
            rf"\b(?:(?:{repeat})(?: (?:is|are))? {permit}|(?:each |any |the same )?({elem})(?: may| can) (?:repeat|be repeated|recur)(?: freely)?|(?:we|i|you) (?:may|can) repeat ({elem})(?: freely)?)\b")
        self.zero=re.compile(r"\b(?:an? |the )?(?:leading (?:zero|0) (?:is (?:allowed|permitted|valid)|can be used)|first digit (?:may|can) be (?:zero|0))\b")
        self.goal=re.compile(r"\b(?:"+_alts(slot["total"])+r"|count (?:all|the number of))\b")
        self.linkset=re.compile(r"\b(?:(?:the )?(?:"+elem+r" (?:are |in |from |of )?)?)?Y\b")
        goal=r"G (?:(?:different|distinct|possible) )?(?:W|H)"
        act=rf"(?:(?:can|could|may) (?:you |we |i )?{make}|are (?:there|possible)|exist)"
        sep=r"(?:using|from|with|over)"
        context=rf"(?:W (?:uses|accepts|takes|draws from) Y|(?:each|every) {place} (?:of (?:a )?W )?(?:may use|can (?:use|take)|takes|accepts) (?:any of |one of |any one of )?(?:the )?Y|(?:the )?(?:allowed |available )?(?:{elem}) (?:are|come from) Y)"
        self.clauses=tuple(re.compile(x) for x in (
            rf"{goal}(?: {act})?(?: {sep} (?:the )?Y)?(?: {act})?",
            rf"(?:given|using|from|with) (?:the )?Y *,? {goal}(?: {act})?",
            r"(?:a |the )?W",r"(?:a |the )?W (?:uses|accepts|takes|draws from) (?:the )?Y",
            context,r"R",r"Z",
        ))
        self.append=re.compile(r"(?:,? (?:if|with|and|where|when|assuming|provided that) |, )(R|Z)(?=$|[.,;!?]| and )")
        self.elem=elem

    def read(self,prompt):
        from moc_count_character_sets import population
        if not isinstance(prompt,str) or len(prompt)>600 or any(x in prompt for x in "@#"):return None
        explicit=population(prompt,self.model["notation"])
        intrinsic=set_population(prompt,self.model)
        if bool(explicit)==bool(intrinsic):return None
        a,b,members,kind=explicit or intrinsic
        # Tokenize a second time after extracting the whole set. Its alternative
        # symbols, including zero, never become candidates for the length port.
        normalized=" ".join((prompt[:a].lower()+" Y "+prompt[b:].lower()).replace("‑","-").split())
        if re.search(r"\bdigits?\b",normalized) and not all(x.isdigit() for x in members):return None
        if re.search(r"\bletters?\b",normalized) and not all(x.isalpha() for x in members):return None
        matches=list(self.head.finditer(normalized))
        heads={self.heads[m[0]] for m in matches}
        if len(heads)!=1:return None
        head=next(iter(heads))
        s=self.head.sub("H",normalized)
        zeros=list(self.zero.finditer(s))
        if len(zeros)>1 or ("0" in members and len(zeros)!=1) or ("0" not in members and zeros):return None
        s=self.zero.sub("Z",s)
        permissions=list(self.permission.finditer(s))
        if len(permissions)!=1:return None
        ref=next((value for value in permissions[0].groups() if value),"")
        if (ref.startswith("digit") or head=="pin") and not all(x.isdigit() for x in members):return None
        s=self.permission.sub("R",s)
        # One of a set denotes a single draw, not a separate length expression.
        s=re.sub(r"\b(?:one|1) of (?:the )?(?=(?:"+self.elem+r" )?Y\b)","one of ",s)
        nums=number_spans(s)
        for i,n in reversed(list(enumerate(nums))):
            if n["value"]==1 and s[n["end"]:].startswith(" of "):continue
            s=s[:n["start"]]+f"@{i}"+s[n["end"]:]
        bound=None
        for pattern in self.length:
            m=pattern.search(s)
            if m:
                idx=int(m[1][1:])
                typ=m[2] if m.lastindex==2 else None
                if typ and typ.startswith("digit") and not all(x.isdigit() for x in members):return None
                if typ and typ.startswith("letter") and not all(x.isalpha() for x in members):return None
                bound=nums[idx];s=s[:m.start()]+"W"+s[m.end():];break
        if bound is None or "@" in s:return None
        s=self.goal.sub("G",s)
        if s.count("G")!=1:return None
        # Leading governors of explicit digit sets have independent meaning.
        s=self.linkset.sub("Y",s)
        # Compound count and permission/zero clauses share their antecedents.
        for _ in range(2):s=self.append.sub(lambda m:". "+m[1],s)
        pieces=[p.strip(" ,") for p in re.split(r"[.;!?]+",s) if p.strip(" ,")]
        if not pieces or not all(any(r.fullmatch(p) for r in self.clauses) for p in pieces):return None
        try:dims=Dimensions(len(members),bound["value"])
        except ValueError:return None
        return dims,dict(kind="typed_finite_credential",credential=head,choices=dict(start=a,end=b,text=prompt[a:b],value=len(members),members=members,kind=kind),
                         slots=dict(text=bound["text"],value=bound["value"]),reuse=permissions[0][0],leading_zero="permitted" if zeros else "outside alphabet",
                         target_contract_id=contract_id(CONTRACT),rule_id=contract_id(key()))

def key():return dict(domain="basic_math",operation="read_bounded_credentials",policy=VERSION)

def materialize(store):
    from moc_count_character_sets import acquire as acquire_notation
    from moc_count_math_language import acquire_slots,written_marks
    data=acquire(store)
    types=data["types"]|additional_types(store)|scope_memberships(store)|resolve_width_probe(store)
    return {**data,"types":types,"notation":list(acquire_notation(store)),"slots":acquire_slots(store),"marks":list(written_marks(store))}

@lru_cache(maxsize=2)
def decode(payload):
    d=zlib.decompressobj()
    raw=d.decompress(b85decode(payload),70000)
    if not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError("Invalid credential grammar")
    return CredentialReader(json.loads(raw))

def lookup(store,prompt):
    rec=store.lookup_execution(key()) or {}
    prog=rec.get("program",())
    if len(prog)!=2 or prog[0]!=VERSION:return None
    return decode(prog[1]).read(prompt)

def refresh(store,rows,calibration):
    from moc_router_cycle import _lock
    if store.lookup_execution(key()):return {"decision":"verified"}
    base=store.lookup_execution(CONTRACT) or {}
    if not base.get("numeric_qualified") or base.get("graph")!=graph():return {"decision":"withheld","reason":"No qualified power graph"}
    if len({r.get("source_group") for r in rows if r.get("qualified")})<3:return {"decision":"withheld","reason":"Too few counting lessons"}
    model=materialize(store)
    reader=CredentialReader(model)
    if not reader.heads:return {"decision":"withheld","reason":"No verified credential nouns"}
    checks=hits=0;errors=[]
    for row in [*rows,*calibration]:
        got=reader.read(row["prompt"])
        annotation=row.get("annotation",{})
        if got and (not row.get("qualified") or (got[0].choices,got[0].slots)!=(annotation.get("choices"),annotation.get("slots"))):errors.append(row["prompt"])
        checks+=1
    for term,entry in model["types"].items():
        for values,length in (([3,4],2),([2,6,8],5),([1,2,4,9],3)):
            marked="{"+", ".join(str(x) for x in values)+"}"
            line=f"How many {length}-digit {entry['plural']} are possible using {marked}"
            for suffix,wanted in ((" if digits may repeat?",True),(" with repetition allowed?",True),(" if digits never repeat?",False),
                                  (" if digits may repeat only in the first two positions?",False),(" with repetition allowed, excluding one result?",False),
                                  (" if we are unsure whether digits may repeat?",False),(" if digits may repeat? What is the largest?",False)):
                found=reader.read(line+suffix)
                if (not found or (found[0].choices,found[0].slots)!=(len(values),length)) if wanted else (found is not None):errors.append(line+suffix)
                hits+=bool(found and wanted);checks+=1
    if errors or hits<4:return {"decision":"withheld","reason":"Calibration failed","errors":errors,"checks":checks,"hits":hits}
    raw=zlib.compress(json.dumps(model,separators=(",",":"),sort_keys=True).encode(),9)
    with _lock(store.path/"count-scope-evidence"/"credential-publish.lock"):
        if not store.lookup_execution(key()):store.admit(key(),[VERSION,b85encode(raw).decode()],
                dict(teacher_request_id=next(iter(model["types"].values()))["receipts"][0],
                    proof="Concrete credential membership and signed policy changes with different alphabets and widths.",calibration=checks))
    return dict(decision="admitted",bytes=len(raw),types=list(model["types"]),checks=checks,hits=hits)

def resolve_width_probe(store):
    """Resolve a teacher/member contradiction using explicit per-character extent."""
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock,_save
    root=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())/"membership"
    out={}
    with _lock(root/"width-review.lock"):
        path=root/"length-reviewed.json"
        if path.exists():return json.loads(path.read_bytes())
        # Only candidates independently correct for all four signed policy
        # decisions and the ambiguity control can enter a focused length review.
        for termfile in sorted(root.glob("*-term.json")):
            tag=termfile.name[:-10]
            d=json.loads(termfile.read_bytes())["native"];names=json.loads(d["answer"]);term=names["singular"].strip().lower();plural=names["plural"].strip().lower()
            if not all(re.fullmatch(r"[a-z]{2,20}",v) for v in (term,plural)):continue
            checks=[]
            for i,expected in enumerate(("YES","NO","YES","NO","UNKNOWN")):
                p=root/(tag+"-member"+str(i)+".json")
                if not p.exists():break
                v=json.loads(p.read_bytes())["native"]
                if json.loads(v["answer"])["verdict"]!=expected:break
                checks.append(v["id"])
            if len(checks)!=5 or (root/(tag+"-member6.json")).exists():continue
            for i,(value,target) in enumerate((("207",False),("72",True),("0",False),("02",True))):
                wid,reply=call(root,tag+f"-align{i}","Audit the length first, exactly as typed, counting every digit. Then check if the two lengths match. Return numeric fields as integers.",
                    f"The {term} entry field accepts exactly TWO digits. The digit keys are 0,2,7, and leading zeros and repetition are allowed. A user typed '{value}'. How many characters were entered, how many are required, and does this entry have the required length?",
                    obj(dict(actual={"type":"integer"},required={"type":"integer"},length_matches={"type":"boolean"})))
                if reply!={"actual":len(value),"required":2,"length_matches":target}:break
                checks.append(wid)
            else:out[term]=dict(plural=plural,receipts=[d["id"],*checks])
        _save(path,out);return out
