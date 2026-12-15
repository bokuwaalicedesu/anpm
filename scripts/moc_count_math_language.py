"""Acquire lexical categories for finite-alphabet counting from the connected teacher.

Only the background learner uses the API. The resident reader consumes a packed,
verified vocabulary and checks a complete typed construction before graph lookup.
"""
from functools import lru_cache
from hashlib import sha256
import json
import re
import zlib
from base64 import b85encode, b85decode

from moc_choice_role_forms import number_spans
from moc_context_links import contract_id
from moc_repeated_choices import CONTRACT, Dimensions, graph

VERSION = "finite-language-grammar.v1"
CLASSES = {
    "unit": "A one-word noun for the atomic marks usable as alternatives in an abstract alphabet. Give singular or plural nouns. They denote the elements themselves.",
    "length": "A one-word noun for the exact number of entries in a linear finite object, independent of its alphabet size.",
    "place": "A noun for one indexed place in an ordered mathematical object. Singular or plural.",
    "menu": "A noun for the collection of available atomic marks in a formal word problem.",
    "permit": "A complete short adjunct stating free repetition of entries is allowed. Include nominal and verbal expressions in ordinary English. Standalone phrases only. Do not add another rule.",
    "auxgoal": "A short verb or verb phrase for the general act of forming an arbitrary mathematical object from its entries. Return bare or passive forms. Exclude sorting, listing, validating and sampling.",
    "ask": "A short interrogative phrase or imperative asking for the total number of distinct outcomes. Include phrases that can introduce a noun phrase following them.",
}
def acquire_vocabulary(store):
    from moc_router_cycle import _lock, _save
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call, obj, STRING
    folder=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())
    folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/"language.lock"):
        finished=folder/"lexicon.json"
        if finished.exists():return json.loads(finished.read_bytes())
        vocab={}
        for kind,definition in CLASSES.items():
            fields={chr(97+i):STRING for i in range(10)}
            author, proposed=call(folder,kind+"-author",
                "Give ten varied expressions for the requested language category. Include ordinary short textbook wording. Use different grammatical forms where applicable. Return expressions only, no explanations.", definition,obj(fields))
            candidates={k:v.lower().strip(" .?!") for k,v in proposed.items() if re.fullmatch(r"[A-Za-z][A-Za-z -]{0,69}[A-Za-z]|[A-Za-z]",v.strip(" .?!"))}
            contrary={"unit":"words with an even count","length":"minimum length","place":"last two only","menu":"banned characters","permit":"repeats are forbidden","auxgoal":"sort","ask":"give one example of"}[kind]
            candidates["counterexample"]=contrary
            ordered=sorted(candidates.values(),key=lambda s:sha256(s.encode()).digest())
            shuffled={f"i{i}":term for i,term in enumerate(dict.fromkeys(ordered))}
            checks={k:{"type":"boolean"} for k in shuffled}
            judge,labels=call(folder,kind+"-validate","Decide whether each expression by itself belongs to the specified grammatical/semantic class. Reject phrases imposing any extra restriction or a different goal. Read the expressions independently.",
                              definition+"\n"+json.dumps(shuffled),obj(checks))
            if any(labels[k] for k,t in shuffled.items() if t==contrary):continue
            for k,term in shuffled.items():
                if labels[k]:vocab.setdefault(kind,{})[term]=[author,judge]
        _save(finished,vocab)
        return vocab

# Each gap is a local syntactic environment. The surface words which fill it are
# acquired from Inkling, and the last alternative is a deliberately wrong witness.
SLOTS = {
    "elem": ("I am designing a written alphabet for a finite language. I may choose from five different ___ each time I write. In ordinary introductory computing these might be typographic or numerical marks.", "written alternatives", "sentences"),
    "pos": ("In an ordered sequence, each indexed ___ receives one entry. What do people call this place?", "indexed place for a single entry", "probability"),
    "alphabet": ("Every symbol must come from one finite ___. What traditional name in formal language theory denotes that collection of available characters?", "the collection of available characters", "dictionary of valid words"),
    "repeat_event": ("I draw letters with replacement to construct a word. The same letter can ___ in that word. Supply verbs or short verb phrases for this.", "occurring more than once", "be banned"),
    "repeat_noun": ("In a formal word the same entry may occur again. This is called ___. Give noun expressions naming that event (singular or plural).", "occurrences of an element more than once", "ranking"),
    "allow": ("The rule is permissive: free reuse of a letter is ___. Give past participles, each one meaning granted permission.", "expressly permitted by the rule", "required"),
    "make": ("With these letters we can ___ a string. Name unrestricted construction verbs, no sorting or additional tests.", "forming an object from its entries", "sort"),
    "total": ("What interrogative or imperative words could go immediately before 'strings can be formed?' or 'the strings' to ask for their cardinality? Use ordinary mathematics language.", "asks for the total number", "describe a sample of")
}
def acquire_slots(store):
    from moc_router_cycle import _lock,_save
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    base=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())/"slot-semantics"
    base.mkdir(parents=True,exist_ok=True)
    with _lock(base/"slot.lock"):
        out={}
        for name,(context,target,bad) in SLOTS.items():
            schema=obj({k:STRING for k in ("most_common","another","singular","technical","everyday","alternative")})
            ident,words=call(base,name+"-fill","Answer as a teacher of elementary combinatorics. Supply short English completions or synonyms in the grammatical form requested. Be linguistically varied. Return the words only.",context,schema)
            terms={v.lower().strip(' .?!') for v in words.values() if re.fullmatch(r'[a-zA-Z][a-zA-Z -]{0,45}',v.strip(' .?!'))}
            terms.add(bad)
            shuffled={f"a{i}":t for i,t in enumerate(sorted(terms,key=lambda w:sha256(w.encode()).digest()))}
            id2,marks=call(base,name+"-read","Read each suggested phrase in the specified grammatical use. Output true only if it independently expresses the requested sense. Reject a different scope or relation.",context+"\nSense: "+target+"\n"+json.dumps(shuffled),obj({k:{"type":"boolean"} for k in shuffled}))
            if any(marks[k] for k in shuffled if shuffled[k]==bad):continue
            out[name]={term:[ident,id2] for k,term in shuffled.items() if marks[k]}
        _save(base/"verified.json",out)
        return out

def acquire_examples(store):
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock
    root=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())/"lexical-worlds"
    root.mkdir(exist_ok=True,parents=True)
    result={}
    with _lock(root/"acquire.lock"):
        for key,domain in {"writing":"written alphabet of an ordinary natural language",
                           "decimal":"decimal and hexadecimal notation",
                           "messages":"a basic communications textbook"}.items():
            source, example=call(root,key+"-term","For each sample provide the singular and plural English names of one entry, as used in an introductory counting problem. Include a concrete example of one written entry. Give no explanations.",
                "Subject: "+domain,obj({k:STRING for k in ("singular","plural","example")}))
            singular,plural=example["singular"].strip().lower(),example["plural"].strip().lower()
            if not all(re.fullmatch("[a-z]{2,16}",x) for x in (singular,plural)):continue
            judge, answers=call(root,key+"-intervention","Consider only the stated count and the rule that every available mark can independently occupy each place. Return integers. An unspecified alphabet size must give -1.",
                f"A two-place string uses any of five {plural} at each place. Count the possible strings. Next use three {plural} instead. Finally you only know one mark, {example['example']}, as an example of the unknown alphabet; how many strings then?",
                obj({k:{"type":"integer"} for k in ("five","three","unknown")}))
            if answers==dict(five=25,three=9,unknown=-1):result.update({k:[source,judge] for k in (singular,plural)})
    return result

def _terms(terms, *, nouns=False):
    words=set(terms)
    if nouns:
        for word in tuple(words):
            if " " in word:continue
            if word.endswith("ies"): words.add(word[:-3]+"y")
            elif word.endswith("s"): words.add(word[:-1])
            elif word.endswith("y") and word[-2] not in "aeiou": words.add(word[:-1]+"ies")
            elif word.endswith(("ch","sh","x")):words.add(word+"es")
            else:words.add(word+"s")
    return "(?:"+"|".join(re.escape(w) for w in sorted(words,key=lambda w:(-len(w),w)))+")" if words else r"(?!)"


class FiniteLanguage:
    def __init__(self, model):
        lex=model["vocab"]; slot=model["slots"]
        self.types=model["types"]
        constructors={v["plural"]:k for k,v in self.types.items()}|{k:k for k in self.types}
        self.constructors=constructors
        c=_terms(constructors)
        e=_terms(set(slot.get("elem",()))|set(model["elements"]),nouns=True)
        p=_terms(slot.get("pos",()),nouns=True)
        a=_terms(slot.get("alphabet",()),nouns=True)
        length=_terms(lex.get("length",()))
        r=_terms(slot.get("repeat_noun",()),nouns=True)
        allow=_terms(slot.get("allow",()))
        allow_phrases=_terms(lex.get("permit",()))
        makes=_terms(set(slot.get("make",()))|set(lex.get("auxgoal",())))
        goal=_terms(slot.get("total",()))
        self.construct=re.compile(r"\b"+c+r"\b")
        # Captures of a numeral keep its original span via the @0/@1 placeholder.
        n=r"(@[01])"
        self.width=self._patterns((
            rf"{c} (?:of |with |having )?(?:a |the )?{length}(?: of| equal to| is)? {n}",
            rf"{length}[- ]{n} {c}",
            rf"{n}[- ](?:{e}|{p}) {c}",
            rf"{c} (?:of|with|having) {n} (?:{p}|{e})(?: (?:long|each))?",
            rf"{c} {n} {e} long",
        ))
        self.size=self._patterns((
            rf"(?:an? |the )?{a} (?:of |with |containing |having )(?:exactly )?{n}(?: (?:different |distinct )?{e})?",
            rf"(?:an? |the )?{n}[- ]{e} {a}",
            rf"(?:an? |the )?{a} (?:has|contains|provides) {n} (?:different |distinct )?{e}",
            rf"{n} (?:different |distinct |available )?{e}",
        ))
        self.reuse=self._patterns((
            allow_phrases,rf"(?:with |allowing )?{r}(?: (?:is |are )?{allow})?",
            rf"(?:each |any |the same )?{e} (?:can|may) (?:be (?:freely )?repeated|repeat|recur)(?: freely)?",
            rf"(?:we |you |i )?(?:can|may) (?:freely )?repeat (?:the |any )?{e}",
            rf"{r} (?:of (?:the )?{e} )?(?:is |are ){allow}",
        ))
        self.goal=re.compile(r"\b"+goal+r"\b")
        # Each complete sentence must reduce to a count, its finite alphabet,
        # its width, or an asserted permission. Punctuation cannot erase a condition.
        subject=r"(?:i|we|one|you)"
        modal=r"(?:can|could|may)"
        action=rf"(?:{modal} (?:{subject} )?{makes}|(?:are|is) (?:possible|there)|exist|are possible)"
        self.sentences=self._patterns((
            rf"G (?:different |distinct |possible )?W (?:{action} )?(?:over|from|with|using|on) A(?: {action})?",
            rf"G (?:different |distinct |possible )?W {action}",
            rf"G (?:different |distinct |possible )?W",
            rf"(?:using|over|from|with|given) A[, ]+G (?:different |distinct |possible )?W(?: {action})?",
            rf"G (?:different |distinct |possible )?W {modal} (?:{subject} )?{makes} (?:using|over|from|with|on) A",
            r"using A",
            rf"(?:each|every) {p} (?:can (?:use|take)|has) (?:any of (?:the )?)?A",
        ))
    @staticmethod
    def _patterns(patterns):
        return [re.compile(r"(?<![\w@])(?:"+p+r")(?!\w)") for p in patterns]

    def read(self,prompt):
        if not isinstance(prompt,str) or len(prompt)>460:return None
        ns=number_spans(prompt)
        if len(ns)!=2:return None
        source=prompt
        for i,n in reversed(list(enumerate(ns))):source=source[:n["start"]]+f"@{i}"+source[n["end"]:]
        s=" ".join(source.lower().strip().replace("‑","-").replace("–","-").split()).rstrip("?.! ")
        heads=list(self.construct.finditer(s))
        if len(heads)!=1:return None
        head=self.constructors[heads[0][0]]
        def replace_one(text,patterns,label):
            for pattern in patterns:
                m=pattern.search(text)
                if m:return text[:m.start()]+label+text[m.end():],int(m[1][1])
            return text,None
        s,width=replace_one(s,self.width,"W")
        s,size=replace_one(s,self.size,"A")
        if size is None or width is None or size==width:return None
        s,goals=self.goal.subn("G",s)
        if goals!=1:return None
        # Strip only complete, positively licensed adjuncts at clause boundaries.
        # A bare noun following "if" is incomplete; "if repetition" has no predicate.
        licensed=False
        for pattern in self.reuse:
            for m in pattern.finditer(s):
                before=s[:m.start()];after=s[m.end():]
                if after and not re.match(r"^\s*[,;.!?]",after):continue
                boundary=re.search(r"(?:^|[.,;!?]\s*|\s+(?:if|when|assuming|where)\s+|\s+(?=with ))$",before)
                if not boundary and m[0].startswith("with "):boundary=re.search(r"\s+$",before)
                if not boundary:continue
                if before.strip().endswith(("if","when","where")) and len(m[0].split())==1:continue
                if m[0] in ("repeat","repetition","recurrence"):continue
                s=before[:boundary.start()].rstrip(" ,;.!?")+(" . " if after.strip(".,;!? ") else "")+after.lstrip(".,;!? ")
                licensed=True
                break
            if licensed:break
        # In textbook notation "all strings of length n over an alphabet" itself
        # names the full Cartesian power. In colloquial "codes" or other uses
        # an affirmative reuse clause must disambiguate the applicable convention.
        explicit_alphabet=any(re.search(r"\b"+re.escape(t)+r"\b",source.lower()) for t in self.alphabets)
        if not licensed and not explicit_alphabet:return None
        parts=[part.strip(" ,") for part in re.split(r"[.;!?]+",s) if part.strip(" ,")]
        if not 1<=len(parts)<=2 or not all(any(p.fullmatch(part) for p in self.sentences) for part in parts):return None
        try:dims=Dimensions(ns[size]["value"],ns[width]["value"])
        except ValueError:return None
        return dims,dict(kind="finite_alphabet_constructor",constructor=head,choices=ns[size],slots=ns[width],
                verified_guards=self.types[head],reuse="explicit" if licensed else "whole finite alphabet",
                target_contract_id=contract_id(CONTRACT),rule_id=contract_id(key()))
    @property
    def alphabets(self):return self._alphabets
    @classmethod
    def compile(cls,model):
        instance=cls(model)
        instance._alphabets=tuple(model["slots"].get("alphabet",()))
        return instance

def key():
    return dict(domain="basic_math",operation="read_finite_language_constructor",policy=VERSION)

@lru_cache(maxsize=2)
def decode(payload):
    d=zlib.decompressobj()
    raw=d.decompress(b85decode(payload),80000)
    if not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError("Invalid finite alphabet vocabulary.")
    return FiniteLanguage.compile(json.loads(raw))

def lookup(store,prompt):
    rec=store.lookup_execution(key()) or {}
    prog=rec.get("program",())
    if len(prog)!=2 or prog[0]!=VERSION:return None
    return decode(prog[1]).read(prompt)

def written_marks(store):
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock
    root=store.path/"count-scope-evidence"/VERSION/contract_id(teacher_configuration())/"mark-identities"
    root.mkdir(exist_ok=True,parents=True)
    out={}
    with _lock(root/"marks.lock"):
        for code,samples,foreign in (("latin","B K J","4"),("base-ten","3 6 8","Q")):
            rid,forms=call(root,code+"-name","Name the conventional basic type of these single written marks, in English. Give a single noun and its plural.",
                            samples,obj(dict(singular=STRING,plural=STRING)))
            one,many=(forms[k].lower().strip() for k in ("singular","plural"))
            if not all(re.fullmatch("[a-z]{2,20}",x) for x in (one,many)):continue
            id2,result=call(root,code+"-test","Classify the two literal marks under the given elementary writing category. Ignore typography. Return a Boolean for each.",
                      f"Type: {one}. Is '{foreign}' one? Is '{samples[0]}' one?",obj({k:{"type":"boolean"} for k in ("first","second")}))
            if result=={"first":False,"second":True}:out.update({t:[rid,id2] for t in (one,many)})
    return out

def refresh(store,rows,calibration):
    from moc_count_constructors import mathematical_types
    from moc_router_cycle import _lock
    current=store.lookup_execution(key())
    if current:return {"decision":"verified","reason":"Previously qualified finite-language grammar."}
    existing=store.lookup_execution(CONTRACT) or {}
    if not existing.get("numeric_qualified") or existing.get("graph")!=graph():
        return {"decision":"withheld","reason":"Missing qualified graph for repeated choices."}
    if len({r.get("source_group") for r in rows if r.get("qualified")})<3:
        return {"decision":"withheld","reason":"Waiting for independent ordered-count lessons."}
    types=mathematical_types(store)
    if not types:return {"decision":"withheld","reason":"No constructor passed the independent type interventions."}
    model=dict(types=types,vocab=acquire_vocabulary(store),slots=acquire_slots(store),elements=written_marks(store))
    reader=FiniteLanguage.compile(model)
    problems=[];hits=0;checks=0
    for r in [*rows,*calibration]:
        got=reader.read(r["prompt"])
        if got:
            wanted=r.get("annotation",{})
            if not r.get("qualified") or (got[0].choices,got[0].slots)!=(wanted.get("choices"),wanted.get("slots")):
                problems.append(r["prompt"])
    # Intervene on the numerical roles separately, invert a condition and
    # change the requested task. The teacher's prior schema tests supply the
    # reference denotation; these authored checks exercise the actual grammar.
    for typ,data in types.items():
        for c,n in ((5,2),(4,3),(3,4)):
            core=f"How many {data['plural']} of length {n} over an alphabet of {c} symbols"
            for ending,desired in ((" are possible?",True),(" if repetition is allowed?",True),(" if repetition is forbidden?",False),
                    (" if the first and last entry match?",False),(" if repetition is allowed only at the end?",False),
                    (" with repetition allowed, excluding one outcome?",False),(" are there, or can you give a sample?",False)):
                marked=reader.read(core+ending)
                checks+=1
                correct=bool(marked and (marked[0].choices,marked[0].slots)==(c,n)) if desired else marked is None
                if not correct:problems.append(core+ending)
                hits+=int(bool(marked) and correct)
    if problems:return {"decision":"withheld","rejected":problems,"checks":checks}
    if hits<4:return {"decision":"withheld","reason":"Insufficient constructive tests."}
    payload=zlib.compress(json.dumps(model,separators=(",",":"),sort_keys=True).encode(),9)
    program=[VERSION,b85encode(payload).decode()]
    with _lock(store.path/"count-scope-evidence"/"math-language-publish.lock"):
        if not store.lookup_execution(key()):
            store.admit(key(),program,dict(teacher_request_id=next(iter(types.values()))["cardinality"],
                    proof="Independently tested constructor denotation, typed operands and full derivation.",
                    calibration=len(rows)+len(calibration),interventions=checks))
    return dict(decision="admitted",bytes=len(payload),constructors=list(types),calibration=len(rows)+len(calibration),interventions=checks,positive_checks=hits)
