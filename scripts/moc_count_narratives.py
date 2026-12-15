"""Compose fully consumed numerical, assignment and permission propositions from verified stories."""
import json
import re
import zlib
from base64 import b85encode
from moc_choice_role_forms import number_spans
from moc_count_scope import lemma
from moc_count_meaning import stem
from moc_repeated_choices import Dimensions

VERSION="count-narrative-clauses.v1"


def key():
    return {"domain":"basic_math","operation":"compose_narrated_count","policy":VERSION}


def normalize(text):
    """Keep every word, negation and preposition. Canonicalize articles, grammatical number and integer spellings."""
    numbers={n["start"]:n for n in number_spans(text)}
    pieces=[];end=0
    for match in re.finditer(r"[A-Za-z]+|\d+|\S",text):
        if match.start()<end:continue
        number=numbers.get(match.start())
        if number:
            pieces.append("#"+str(number["value"]));end=number["end"];continue
        word=match[0].casefold()
        if word not in ("the","an","a"):
            pieces.append(lemma(word) if word.isalpha() else word)
    return " ".join(pieces)


def parts(text):
    if not 10<len(text)<650 or text.count('?')!=1 or not text.rstrip().endswith('?'):return ()
    # Subordinate clauses carry dependencies across their boundary. The
    # unqualified declarative fragment compiler cannot discharge them.
    if re.search(r"\b(?:if|unless|whether|except|otherwise|whenever|provided|without|not|cannot)\b",text,re.I):return ()
    result=re.split(r"\s*(?:[.;,!?]+|\band\b|\bbut\b)\s*",text.strip(),flags=re.I)
    return tuple(normalize(item) for item in result if item.strip())


def pattern(part,c,s):
    """Only replace the two controlled quantities. Keep all referent and polarity words."""
    t=part.split()
    for i,w in enumerate(t):
        if w=="#"+str(c):t[i]="$c"
        if w=="#"+str(s):t[i]="$s"
    return " ".join(t)


def compile_model(stories):
    """Each record supplies a prompt, independently established substitutions, and a minimally changed rule."""
    sources=[]
    for rec in stories:
        if not rec.get("qualified"):continue
        q=rec["free"];c,s=rec["choices"],rec["slots"]
        checks=rec["checks"]
        if c==s or len(checks)!=4 or any(t["actual"]!=t["expected"] or not t["id"] for t in checks):continue
        if c**s not in [v["expected"] for v in checks]:continue
        source=parts(q)
        if not source:continue
        base=[pattern(v,c,s) for v in source]
        if not any("$c" in t for t in base) or not any("$s" in t for t in base):continue
        anti=rec["restricted"]
        if len(anti)>len(q)+20:continue
        # The negated modal must differ only in its operator, established by
        # a real teacher contrast on this very story and by its numeric grade.
        aliases=(("cannot","can"),("may not","may"))
        if not any(anti.replace(left,right,1)==q for left,right in aliases):continue
        checksum=next((v["id"] for v in checks if v["prompt"]==q),None)
        if checksum:sources.append([base,checksum])
    return {"sources":sources}


def matches(pattern,clause,bound):
    left,right=pattern.split(),clause.split()
    if len(left)!=len(right):return None
    out=dict(bound)
    for token,actual in zip(left,right):
        if token in ("$c","$s"):
            if not actual.startswith("#") or not actual[1:].isdigit():return None
            n=int(actual[1:])
            if not (2<=n<=32 if token=="$c" else 1<=n<=16) or out.setdefault(token,n)!=n:return None
        elif token!=actual:return None
    return out


def read(model,prompt):
    atoms=parts(prompt)
    if not atoms:return None
    # Full factual packets are certified in a source, with one position for
    # every substatement. The final total query stays last. Non-quantitative
    # propositions are composable only for an identical typed interface.
    for proof,sid in model["sources"]:
        if len(proof)!=len(atoms):continue
        q=matches(proof[-1],atoms[-1],{})
        if q is None:continue
        answers=[]
        def walk(i,unused,b):
            if i==len(atoms)-1:
                if set(b)=={"$c","$s"}:answers.append(b)
                return
            for j in unused:
                add=matches(proof[j],atoms[i],b)
                if add is not None:walk(i+1,unused-{j},add)
        walk(0,set(range(len(proof)-1)),q)
        if answers:
            unique={(b['$c'],b['$s']) for b in answers}
            if len(unique)==1:
                c,s=unique.pop()
                return Dimensions(c,s),dict(kind="teacher_checked_story_atoms",full_clause_count=len(atoms),source=sid)
    return None


def admit(store,stories,controls, *, rows=(),atoms=None):
    from moc_repeated_choices import CONTRACT,graph
    current=store.lookup_execution(CONTRACT) or {}
    if not current.get("numeric_qualified") or current.get("graph")!=graph():
        return {"decision":"withheld","reason":"No verified arithmetic target."}
    model=compile_model(stories)
    model["atoms"]=atom_patterns(rows,atoms or {})
    if not model["sources"] and not any(len(t)>1 for t in model["atoms"].values()):return {"decision":"withheld","reason":"No signed, numerically grounded stories."}
    if any(read(model,prompt) for prompt in controls):
        return {"decision":"withheld","reason":"A rejected scope entered a source clause cover."}
    packed=zlib.compress(json.dumps(model,separators=(",",":")).encode(),9)
    program=[VERSION,b85encode(packed).decode()]
    prior=store.lookup_execution(key())
    if prior and prior["program"]!=program:return {"decision":"withheld","reason":"Serving generation differs."}
    if not prior:store.admit(key(),program,dict(teacher_request_id=(model["sources"][0][1] if model["sources"] else next(v[1] for terms in model["atoms"].values() for v in terms.values())),proof="Numerical and no-reuse counterfactuals; complete clause preservation."))
    return {"decision":"verified" if prior else "admitted","packed_bytes":len(packed),"sources":len(model["sources"])}


def lookup(store,prompt,scope=None):
    if not isinstance(prompt,str) or len(prompt)>650 or not prompt.endswith("?"):return None
    from moc_count_finite_relations import stored
    p=(store.lookup_execution(key()) or {}).get("program",[])
    if len(p)!=2 or p[0]!=VERSION:return None
    model=stored(p[1]); result=read(model,prompt)
    if not result and scope:
        options={}
        for alt,receipts in variants(model,prompt):
            hit=read(model,alt) or scope.predict(alt)
            if hit and hit[0] is not None:
                dims=hit[0]
                options[(dims.choices,dims.slots)]=(dims,dict(kind="teacher_signed_predicate_substitution",
                    native_checks=list(receipts),upstream_rule=hit[1].get("kind"),verified_reading=alt))
        if len(options)==1:result=next(iter(options.values()))
    if result:
        from moc_context_links import contract_id
        from moc_repeated_choices import CONTRACT
        result[1].update(rule_id=contract_id(key()),target_contract_id=contract_id(CONTRACT))
    return result


def atom_patterns(rows,atoms):
    """Admit only unary repeat predicates or statements about order, with no conditional or additional clause."""
    labels={lemma(w) for r in rows if r.get("qualified") for w in
            (r.get("names",{}).get("choices_noun",""),r.get("names",{}).get("slots_noun","")) if w.isalpha()}
    labels.update(["value","option","choice"])
    terms={}
    for kind,probes in atoms.items():
        for item in probes:
            if not item.get("admitted") or len(item.get("checks",()))!=2:continue
            expr=item["phrase"].casefold();q=normalize(expr)
            if not 2<=len(q.split())<=12 or re.search(r'\b(?:and|or|but|so|whether|when|if|except|anywhere|only|at|every|freely again at|sometimes)\b|[,:;!?]',q):continue
            # Clauses that add a material cardinality or an extra condition
            # cannot be exchanged even if their repetition probe passed.
            if re.search(r'\b(?:over|under|between|before|after|until|other|unlimited supply)\b|#',q) and not q.endswith('more than #1'):continue
            words=q.split()
            if kind=='ordered':
                # Order alone is the subject. "All switches are numbered"
                # additionally constrains a particular set of recipients.
                if not (words[0]=='order' and len(words)<=3):continue
                group='order'
            else:
                if not any(w in words for w in ('repeat','repetition','recur','again','reused','reusing')) and not q.endswith("more than #1"):continue
                targets={w for w in words if w in labels}
                if len(targets)>1:continue
                if targets:
                    target=next(iter(targets))
                    if target in ("value","choice","option"):group="reuse"
                    else:group="reuse/"+target
                elif set(words)&{'repeat','repetition'} and len(words)<=4:
                    group="reuse"
                else:continue
            terms.setdefault(group,{})[q]=[expr,item["checks"][-1]["teacher"]]
    return terms


def variants(model,prompt):
    """Swap independently certified equivalent predicate clauses; every other span stays verbatim."""
    if not isinstance(prompt,str) or not parts(prompt):return
    changes=[];offset=0
    for delimiter in re.finditer(r"[,.;?!]|\band\b|\bbut\b",prompt,re.I):
            start,end=offset,delimiter.start();offset=delimiter.end()
            clause=prompt[start:end];q=normalize(clause)
            for group,terms in model.get("atoms",{}).items():
                if q not in terms:continue
                # Domain-neutral permissions can replace other neutral
                # permissions. A typed override stays within its referent.
                for k,(surface,proof) in terms.items():
                    if k==q:continue
                    replacement=clause[:len(clause)-len(clause.lstrip())]+surface+clause[len(clause.rstrip()):]
                    changes.append((start,end,replacement,terms[q][1],proof))
    for a,b,t,old,new in changes[:12]:
        yield prompt[:a]+t+prompt[b:],(old,new)
