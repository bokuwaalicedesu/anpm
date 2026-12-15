"""Certify and read explicit finite alphabets before binding numerical operands.

The reader turns an entire typed set expression into a single operand. Digits in
that expression name members, so the remaining numeral parser never sees them.
"""
from hashlib import sha256
import json
import re

from moc_context_links import contract_id

FORMAT="finite-character-set.v1"

def acquire(store):
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock,_save
    path=store.path/"count-scope-evidence"/FORMAT/contract_id(teacher_configuration())
    path.mkdir(exist_ok=True,parents=True)
    with _lock(path/"symbols.lock"):
        old=path/"accepted.json"
        if old.exists():return json.loads(old.read_bytes())
        certified={}
        for k,(a,b) in {"braces":("{","}"),"inline":("",""),"brackets":("[","]")}.items():
            ids=[]
            # Grade exact denotations and an out-of-set control in separate
            # calls. Cardinality alone cannot establish alphabet membership.
            def ask(name,task,query,schema):
                key,labels=call(path,k+"-"+name,task,query,schema)
                ids.append(key)
                return labels
            def span(members):return a+", ".join(members)+b
            alpha=span(["7","0","4"])
            results=ask("members","Read the explicitly specified alphabet. Answer true for a mark available in it and false otherwise.",
                        f"The available symbols are {alpha}. Is each mark available? A: 0. B: 3. C: 4. D: 7. E: 1.",
                        obj({s:{"type":"boolean"} for s in "abcde"}))
            if results!={"a":True,"b":False,"c":True,"d":True,"e":False}:continue
            spec=span(["X","M"])
            limits=ask("elements","Select each candidate which is an ordered sequence having exactly two entries from the indicated alphabet. Reuse is allowed.",
                      f"Alphabet: {spec}; A: MM, B: MX, C: XM, D: XX, E: M, F: XL, G: XMX.",
                      obj({s:{"type":"boolean"} for s in "abcdefg"}))
            if list(limits.get(s) for s in "abcdefg")!=[True]*4+[False]*3:continue
            right=True
            for label,alphabet,width,expected,extra in (("size",["X","M","K","P"],2,16,""),("width",["X","M"],3,8,""),
                    ("constraint",["X","M","K"],2,6,"The first entry must differ from the last.")):
                value=ask(label,"Count complete outcomes, return the exact integer only.",
                    f"The alphabet contains exactly these symbols: {span(alphabet)}. Find the number of strings of length {width} with reuse allowed. {extra}",obj({"answer":{"type":"integer"}}))
                if value.get("answer")!=expected:right=False;break
            if right:certified[k]=ids
        _save(old,certified)
        return certified

def atoms(text):
    # Marks are literal characters. A range, a repeated entry, an ellipsis, an
    # added alternative or a case-colliding alphabet requires separate evidence.
    pattern=r"[A-Za-z0-9](?:\s*,\s*[A-Za-z0-9])*(?:\s*,?\s+(?:or|and)\s+[A-Za-z0-9])?"
    if not re.fullmatch(pattern,text.strip()):return None
    out=re.split(r"\s*,?\s+(?:or|and)\s+|\s*,\s*",text.strip())
    if len(out)<2 or len(out)>32 or len(set(s.lower() for s in out))!=len(out):return None
    return out

def population(prompt,verified):
    forms=[]
    for k,pat in (("braces",r"\{([^{}]+)\}"),("brackets",r"\[([^\[\]]+)\]")):
        if k not in verified:continue
        for match in re.finditer(pat,prompt):
            items=atoms(match[1])
            if items:forms.append((match.start(),match.end(),items,k))
    if not forms and "inline" in verified:
        # An unbracketed list needs a governor, otherwise e.g. an introductory
        # worked example might be mistaken for the whole finite set.
        pat=r"\b(?:alphabet|symbols|letters|digits|characters|marks)\s*(?:of\s+|are\s+|is\s+|[=:]\s*|\s+)([a-z0-9](?:\s*,\s*[a-z0-9])+(?:\s*,?\s+(?:or|and)\s+[a-z0-9])?)(?![a-z0-9])"
        for m in re.finditer(pat,prompt,re.I):
            items=atoms(m[1])
            if items:forms.append((m.start(1),m.end(1),items,"inline"))
    return forms[0] if len(forms)==1 else None

def arities(store):
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock,_save
    folder=store.path/"count-scope-evidence"/FORMAT/contract_id(teacher_configuration())/"arity"
    folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/"train.lock"):
        old=folder/"verified.json"
        if old.exists():return json.loads(old.read_bytes())
        verified={}
        for count in (2,3,4):
            tag=str(count)
            author,names=call(folder,"names"+tag,"Give the common English technical term, singular and plural. Write only the mathematical noun phrase including any modifier needed to specify ordering.",
                           f"One element of a Cartesian product of {count} indexed sets is called what?",obj(dict(singular=STRING,plural=STRING)))
            s,p=(names[k].strip().lower() for k in ("singular","plural"))
            if not all(re.fullmatch("[a-z]+(?:[- ][a-z]+){0,3}",x) for x in (s,p)):continue
            ids=[author];correct=True
            for step,(query,target) in enumerate(((f"How many entry positions does each {s} have?",count),
                (f"Count the {p} over choices M and N with repetition allowed.",2**count),
                (f"Count the {p} over choices M,N,Q with repetition allowed.",3**count),
                (f"How many {p} of choices M,N are possible if every entry must be M?",1))):
                check,reply=call(folder,tag+"-check"+str(step),"Solve the stated mathematics problem. Return one integer or -1 if it is undetermined.",query,obj({"count":{"type":"integer"}}))
                ids.append(check)
                if reply["count"]!=target:correct=False;break
            if correct:
                check,answer=call(folder,"swap"+tag,"Swapping the order of two different entries changes some mathematical objects. Are the two indicated objects the same or different as objects of the given type?",
                    f"Type: {s}. Compare {tuple(['M','N']+['M']*(count-2))} and {tuple(['N','M']+['M']*(count-2))}.",
                    obj({"same":{"type":"boolean"}}))
                if answer["same"] is False:verified[s]=dict(plural=p,arity=count,receipts=[*ids,check])
        _save(old,verified)
        return verified

def coordinate_types(store):
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj
    from moc_router_cycle import _lock,_save
    # Preserve the original teacher's shorter "over choices" readings in their
    # own ledger and ask unambiguous finite-membership questions independently.
    first=arities(store)
    base=store.path/"count-scope-evidence"/FORMAT/contract_id(teacher_configuration())/"arity"
    root=base/"coordinate-domain";root.mkdir(exist_ok=True)
    with _lock(root/"coordinate.lock"):
        record=root/"verified.json"
        if record.exists():return json.loads(record.read_bytes())
        table=dict(first)
        for n in (2,3,4):
            a=json.loads((base/f"names{n}.json").read_bytes())["native"]
            names=json.loads(a["answer"]);s=names["singular"].lower().strip();p=names["plural"].lower().strip()
            if not all(re.fullmatch(r"[a-z]+(?:[- ][a-z]+){0,3}",x) for x in (s,p)) or s in table:continue
            ids=[a["id"]]; good=True
            def ask(suffix,question,schema):
                i,r=call(root,str(n)+suffix,"Answer the precise mathematical question about the type named in the prompt. Use elementary Cartesian-product semantics. An unspecified cardinality is -1.",question,obj(schema))
                ids.append(i);return r
            ix={"count":{"type":"integer"}}
            for label,prompt,target in (("width",f"What is the number of coordinates in one {s}?",n),
                ("limit2",f"Each coordinate of an {s} is independently either black or white. How many different {p} does this permit?",2**n),
                ("limit3",f"Each coordinate of an {s} independently takes any value in {{1,2,3}}. How many {p} can you form?",3**n),
                ("one",f"Every coordinate of an {s} must equal zero. How many distinct {p} are available?",1)):
                if ask(label,prompt,ix)["count"]!=target:good=False;break
            if not good:continue
            left=tuple([0,1]+[0]*(n-2));right=tuple([1,0]+[0]*(n-2))
            answer=ask("swap",f"As {p}, are {left} and {right} equal to each other?",{"same":{"type":"boolean"}})
            if not answer["same"]:table[s]=dict(plural=p,arity=n,receipts=ids)
        _save(record,table);return table

def typed_letters(store):
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj
    from moc_router_cycle import _lock
    parent=store.path/"count-scope-evidence"/"finite-language-grammar.v1"/contract_id(teacher_configuration())/"lexical-worlds"
    root=parent/"identities";root.mkdir(exist_ok=True)
    answer={}
    with _lock(root/"classes.lock"):
        for f in parent.glob("*-term.json"):
            obj0=json.loads(f.read_bytes())["native"];labels=json.loads(obj0["answer"])
            term=labels['singular'].strip().lower();plural=labels['plural'].strip().lower()
            if not all(re.fullmatch(r"[a-z]{2,20}",x) for x in (term,plural)):continue
            j,r=call(root,term+"-test","Interpret the stated noun as a category of individual written marks. Use ordinary English. A named written mark either is or is not an instance of the category.",
                f"Category: {term}. Is capital A an instance? Is lower-case b an instance? Is the digit 8 an instance? Is a paragraph an instance?",
                obj({k:{"type":"boolean"} for k in ("capital_A","lower_b","eight","paragraph")}))
            if r==dict(capital_A=True,lower_b=True,eight=False,paragraph=False):answer.update({t:[obj0["id"],j] for t in (term,plural)})
    return answer

def number_systems(store):
    from moc_count_code_domain import acquire as qualify_sets
    from moc_connected_teacher import teacher_configuration
    from moc_count_guard_language import call,obj,STRING
    from moc_router_cycle import _lock,_save
    verified=qualify_sets(store)
    data=dict(sets=verified["sets"],ranges=verified["ranges"],modifiers={})
    folder=store.path/"count-scope-evidence"/FORMAT/contract_id(teacher_configuration())/"notation-adjectives"
    folder.mkdir(exist_ok=True,parents=True)
    with _lock(folder/"acquire.lock"):
        path=folder/"verified.json"
        if path.exists():return json.loads(path.read_bytes())
        for name,entry in data["sets"].items():
            tag=sha256(name.encode()).hexdigest()[:12]
            vocab,answer=call(folder,tag+"-name","Give just the single ordinary computing adjective that states the full alphabet in this description. Return NONE if the description leaves the alphabet open.",
                f"A string built over the set of {name}.",obj({"adjective":STRING}))
            term=answer["adjective"].strip().lower()
            if not re.fullmatch(r"[a-z]{2,16}",term) or term=="none":continue
            ids=[vocab]
            for width in (2,3):
                rid,q=call(folder,tag+"-width"+str(width),"How many distinct complete outcomes are there? An extra unknown condition gives -1. Use standard formal-language notation.",
                      f"All {term} strings of length {width}.",obj({"n":{"type":"integer"}}))
                ids.append(rid)
                if q["n"]!=len(entry["members"])**width:break
            else:
                rid,q=call(folder,tag+"-restrict","Return the number of complete strings meeting the requirement.",
                    f"Consider {term} strings of length three. All characters must be identical. How many?",obj({"n":{"type":"integer"}}))
                if q["n"]==len(entry["members"]):data["modifiers"][term]=dict(source=name,members=entry["members"],receipts=[*ids,rid])
        _save(path,data)
        return data
