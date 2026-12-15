"""Induce four complete typed fragments of a Cartesian-power question from verified tutor language."""
from functools import lru_cache
from hashlib import sha256
import json,re
from pathlib import Path

from moc_count_scope import lemma
from moc_choice_role_forms import number_spans
from moc_count_guard_language import call,obj,STRING

VERSION="count-assertion-tiles.v1"
KEYS=("layout","assignment","supply","request")
VARIABLES={"positions":"@s","position":"@s","options":"@c","option":"@c","outputs":"@o","output":"@o"}
STYLES=("a terse specification","ordinary conversation","a short mathematical puzzle","a direct instruction",
        "a measurement protocol","a concise definition","a specialist describing a task","a beginner asking a question")
GLOSSES=(
    "State that the output has exactly 3 distinct, ordered positions. Use the literal nouns 'output' and 'position'.",
    "State that every position is filled with exactly one of 5 different options. Use the literal nouns 'position' and 'option'.",
    "State that an option is freely reusable and every earlier choice leaves every option available for the next position. Use 'option' if referring to selected values.",
    "Ask for the total possible completed outputs. Use the literal noun 'output'.")
CTX=("An output has exactly 3 distinguishable positions in order.","Every position is filled with one of 5 distinct options.",
     "All choices are independent and options are available again at each position.","How many completed outputs are possible?")
TRUTH={"type":"boolean"}
NUMBER={"type":"integer"}


def tokens(s):
    ns={n['start']:n for n in number_spans(s)}
    result=[];end=0
    for m in re.finditer(r"[A-Za-z]+|[0-9]+|[^\w\s]",s):
        if m.start()<end:continue
        n=ns.get(m.start())
        if n:
            result.append("#"+str(n["value"]));end=n["end"]
        elif m[0].lower() not in ("the","a","an") and m[0] not in ",;.!":
            result.append(lemma(m[0]))
    return tuple(result)


def template(s,k):
    t=tokens(s)
    return tuple(VARIABLES.get(w,"$s" if k=="layout" and w=="#3" else
                                  "$c" if k=="assignment" and w=="#5" else w) for w in t)


def acquire(folder,style):
    folder.mkdir(exist_ok=True,parents=True)
    p={k:STRING for k in KEYS}
    if style in STYLES[4:]:
        instruction=("Write fresh everyday English as a puzzle author. Four connected but independently readable "
                     "fragments are needed. Do not copy the brief. Use only these words for the three entity roles: "
                     "position, option, output (singular/plural allowed). Use digits 3 for the length and 5 for size. "
                     "Speak naturally in the assigned style. An example must be a question only in the request field.")
        brief=("Express this task in your own English: layout means an indexed length-three output with numbered places; "
               "assignment means one mandatory selection per place, alphabet size five; supply means unconstrained reuse "
               "of the entire alphabet forever; request means cardinality of the resulting set. "
               "Avoid 'exactly 3 distinct, ordered positions' and 'every earlier choice leaves every option available'. "
               "Write simple, short clauses. Style: "+style)
        ident,source=call(folder,"draft",instruction,brief,obj(p))
    else:
        ident,source=call(folder,"draft","Express four facts as four short independent English clauses, each "
                      "under twenty words. No extra restrictions or arithmetic. Format each string as its own sentence. "
                      "Use the specified nouns with normal inflection, and digits for the counts 3 and 5.",
                      "Style: "+style+". "+" ".join(k+": "+v for k,v in zip(KEYS,GLOSSES)),obj(p))
    accepted={}
    for i,k in enumerate(KEYS):
        q=source[k].strip()
        pat=template(q,k)
        need=({"@o","@s","$s"},{"@s","@c","$c"},set(),{"@o"})[i]
        if not need<=set(pat) or not 2<=len(pat)<=30:continue
        # Two missing-rule counterfactuals verify each fragment's unique
        # contribution in context. Other three facts come from the formal
        # control. The missing condition is supplied solely by Inkling's language.
        instruction=("Does this actual sentence explicitly convey the entire stated mathematical fact? "
                     "Read any quantifier and polarity literally. Also decide if the sentence imposes a further "
                     "restriction beyond the fact. Do not infer an omitted rule from typical puzzles.")
        vid,v=call(folder,k+"-scope",instruction,"Fact: "+GLOSSES[i].split(" Use")[0]+"\nSentence: "+q,
                   obj(dict(entails=TRUTH,extra_restriction=TRUTH)))
        if not v["entails"] or v["extra_restriction"]:continue
        pieces=list(CTX);pieces[i]=q
        ids=[ident,vid]
        ok=True
        for j,(c,s) in enumerate(((5,3),(4,2))):
            question=" ".join(pieces)
            question=re.sub(r"\b5\b",str(c),re.sub(r"\b3\b",str(s),question))
            wid,w=call(folder,k+"-value"+str(j),"Solve this question using only its stated rules. Give the integer total, or -1 when not determined.",question,obj({"number":NUMBER}))
            ids.append(wid)
            if w["number"]!=c**s:ok=False;break
        if ok:accepted[k]={"words":list(pat),"ids":ids,"source":q}
    return accepted


def canonical(seq):
    # Grammatical equivalences retain compulsory versus optional assignment,
    # negation and all restrictions. Neither domain verbs nor subject nouns
    # obtain a mathematical denotation here.
    articles={"a","an","the"}
    seq=[w for w in seq if w not in articles]
    return tuple("∀" if w in ("every","each") else w for w in seq)


def from_sources(rows,acquired):
    from moc_count_scope import _positive,_marked,words,parts,_literal
    heads={v:set() for v in ("@s","@c","@o")}
    tags={"slots":"@s","choices":"@c","outcomes":"@o"}
    pooled={}
    def keep(seq,flags,source):
        pat=canonical(seq)
        if len(pat)<2 or len(pat)>45 or not flags:return
        # Save only a verified clause and its properties. A negative quote
        # never contributes a positive atom through a common substring.
        pooled.setdefault((pat,tuple(sorted(flags))),source)
    for row in rows:
        if not row.get("qualified"):continue
        compiled=_positive(row)
        if not compiled:continue
        names,_,_=compiled
        for k,v in names.items():heads[tags[k]].add(v)
        a=row["annotation"]
        evidence={k:_literal(row["prompt"],a[k+"_evidence"]) for k in ("ordered","filled","independent_reuse","total_count")}
        for seg,q in parts(words(row["prompt"])):
            marks=_marked(seg,row["prompt"],row.get("spans",{}),row.get("fixed",{}),names)
            seq=[{"@slots":"@s","@choices":"@c","@outcomes":"@o","$slots":"$s","$choices":"$c"}.get(w,w) for w in marks]
            if any(w.startswith("$") and "=" in w for w in seq):continue
            flags={k for k,sp in evidence.items() if sp and seg[0].start<=sp[0] and sp[1]<=seg[-1].end}
            if "$c" in seq:flags.add("C")
            if "$s" in seq:flags.add("S")
            if q:seq.append("?")
            keep(seq,flags,row["label_id"])
    for group in acquired:
        for k,tile in group.items():
            seq=template(tile["source"],k)
            flags=({"ordered","S"},{"filled","C"},{"independent_reuse"},{"total_count"})[KEYS.index(k)]
            keep(seq,flags,tile["ids"][0])
    for tag,word in (("@s","position"),("@c","option"),("@o","output")):heads[tag].add(word)
    return {"head":{k:sorted(x) for k,x in heads.items()},
            "claims":[[list(p),list(bits),sid] for (p,bits),sid in pooled.items()]}


class Assertions:
    def __init__(self,model):
        self.head={k:set(vals) for k,vals in model['head'].items()}
        self.claims=model['claims']
        self.byhead={}
        for tile in self.claims:
            self.byhead.setdefault(tile[0][0],[]).append(tile)

    def read(self,prompt):
        if not 15<=len(prompt)<=650:return None
        seq=canonical(tokens(prompt))
        if not 5<=len(seq)<=100:return None
        answers={};counter=0
        def visit(i,b,hits,proof):
            nonlocal counter
            counter+=1
            if counter>2500:return
            if i==len(seq):
                if ({"C","S","ordered","filled","independent_reuse","total_count","target","value"}<=hits
                        and set(b)>={"$s","$c","@s","@c","@o"}):
                    answers[(b["$c"],b["$s"])]=proof
                return
            # A conjunction can connect two complete attested clauses. It
            # grants no proof on its own or at an utterance boundary.
            if proof and seq[i]=="and" and i+1<len(seq) and seq[i+1]!="and":
                visit(i+1,b,hits,proof)
            candidates=list(self.byhead.get(seq[i],()))
            for key,values in self.head.items():
                if seq[i] in values:candidates+=self.byhead.get(key,[])
            if seq[i].startswith("#"):
                candidates+=self.byhead.get("$s",[])+self.byhead.get("$c",[])
            for pat,bits,sid in candidates:
                if i+len(pat)>len(seq):continue
                bound=dict(b)
                for w,token in zip(pat,seq[i:]):
                    if w in ("$c","$s"):
                        if not token.startswith("#"):break
                        n=int(token[1:])
                        if not 2<=n<=(32 if w=="$c" else 16) or bound.setdefault(w,n)!=n:break
                    elif w in self.head:
                        if token not in self.head[w] or bound.setdefault(w,token)!=token:break
                        if any(bound.get(k)==token for k in self.head if k!=w):break
                    elif w!=token:break
                else:
                    observed=set(bits)
                    if "@o" in pat and "@s" in pat and ("ordered" in bits or "S" in bits):observed.add("target")
                    if "@s" in pat and "@c" in pat and ("C" in bits or "filled" in bits):observed.add("value")
                    visit(i+len(pat),bound,hits|observed,proof+[(sid,sorted(observed))])
        visit(0,{},set(),[])
        if len(answers)!=1 or counter>2500:return None
        from moc_repeated_choices import Dimensions
        (c,s),proof=next(iter(answers.items()))
        return Dimensions(c,s),dict(kind="teacher_certified_count_tiles",scope="complete typed assertion cover",clauses=proof)


def checkpoint(n):
    return dict(domain="basic_math",operation="read_complete_count_assertions",policy=VERSION,generation=n)


def latest(store):
    lo,hi=-1,0
    while store.lookup_execution(checkpoint(hi)):
        lo,hi=hi,2*hi+1
    while hi-lo>1:
        mid=(lo+hi)//2
        if store.lookup_execution(checkpoint(mid)):lo=mid
        else:hi=mid
    return (lo,store.lookup_execution(checkpoint(lo))["program"]) if lo>=0 else (-1,None)


@lru_cache(maxsize=2)
def load_reader(encoded):
    from base64 import b85decode
    import zlib
    d=zlib.decompressobj()
    value=d.decompress(b85decode(encoded.encode()),2_000_000)
    if d.unconsumed_tail or d.unused_data or not d.eof:raise ValueError("Invalid count assertions.")
    return Assertions(json.loads(value))


def lookup(store,prompt):
    n,p=latest(store)
    if not p or len(p)!=2 or p[0]!=VERSION:return None
    observed=load_reader(p[1]).read(prompt)
    if observed:
        from moc_repeated_choices import CONTRACT
        from moc_context_links import contract_id
        observed[1].update(rule_id=contract_id(checkpoint(n)),generation=n,target_contract_id=contract_id(CONTRACT))
    return observed


def persist(store,model,evidence):
    import zlib
    from base64 import b85encode
    from moc_router_cycle import _lock
    blob=zlib.compress(json.dumps(model,separators=(",",":"),sort_keys=True).encode(),9)
    program=[VERSION,b85encode(blob).decode()]
    with _lock(store.path/"count-scope-evidence"/"count-assertion-tiles.lock"):
        n,previous=latest(store)
        if previous==program:return dict(decision="verified",generation=n,bytes=len(blob))
        store.admit(checkpoint(n+1),program,evidence)
    return dict(decision="admitted",generation=n+1,bytes=len(blob))


def refresh(store,rows,calibration):
    from moc_repeated_choices import CONTRACT,graph
    from moc_router_cycle import _save
    from moc_connected_teacher import teacher_configuration
    from moc_ram_guard import require_headroom
    qualified=[r for r in rows if r.get("qualified")]
    if len(qualified)<3 or (store.lookup_execution(CONTRACT) or {}).get("graph")!=graph():
        return dict(decision="withheld",reason="Type and argument calibration needs three certified problems.")
    digest=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
    folder=store.path/"count-scope-evidence"/VERSION/digest
    index=min(len(STYLES)-1,len(qualified)//8)
    learned=folder/str(index)/"learned.json"
    # One authoring lesson per threshold in accumulated positive source count.
    if not learned.is_file():
        require_headroom()
        _save(learned,acquire(learned.parent,STYLES[index]))
    corpus=[json.loads(f.read_bytes()) for f in sorted(folder.glob("*/learned.json"))]
    data=from_sources(rows,corpus)
    reader=Assertions(data)
    def correct(r):
        result=reader.read(r["prompt"])
        if not result:return True
        return r.get("qualified") and (result[0].choices,result[0].slots)==(r["annotation"]["choices"],r["annotation"]["slots"])
    if any(not correct(r) for r in [*calibration,*rows]):
        return dict(decision="withheld",reason="An observed boundary or operand assignment regressed.")
    wins=0
    for k in ("layout","assignment","supply","request"):
        if not any(k in group for group in corpus):
            return dict(decision="withheld",reason="Unverified assertion family.")
    order=("assignment","layout","supply","request")
    clauses=[next(g[k]["source"] for g in corpus if k in g) for k in order]
    for options,places in ((4,2),(6,4)):
        task=" ".join(clauses)
        task=re.sub(r"\b3\b",str(places),re.sub(r"\b5\b",str(options),task))
        result=reader.read(task)
        if not result or (result[0].choices,result[0].slots)!=(options,places):continue
        if reader.read(task+" Apply a further unstated rule."):continue
        wins+=1
    if wins!=2:return dict(decision="withheld",reason="Crossed assertion or scope perturbation failed.")
    checks=[sid for g in corpus for t in g.values() for sid in t["ids"]]
    return persist(store,data,dict(teacher_request_id=checks[0],native_checks=sorted(set(checks)),
                    proof="Verified signed clauses; two new input bindings; source and negative calibration."))
