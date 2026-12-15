"""Join teacher-verified statements using typed noun and numerical operands."""
from base64 import b85decode, b85encode
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
import re
import zlib

from moc_choice_role_forms import number_spans
from moc_context_links import contract_id
from moc_repeated_choices import CONTRACT, Dimensions, graph

FORMAT = "ordered-counting-applicability.v1"
GUARDS = ("ordered","filled","independent_reuse","total_count")
ROLES = ("choices","slots")
NOUNS = ("choices","slots","outcomes")
WORD = re.compile(r"[^\W\d_]+|[0-9]+|[^\w\s]",re.UNICODE)
MAX_ALTERNATIVES = 512


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    end: int


def lemma(word):
    word=word.casefold()
    if len(word)>4 and word.endswith("ies"):
        return word[:-3]+"y"
    if len(word)>4 and word.endswith(("xes","ches","shes")):
        return word[:-2]
    if len(word)>3 and word.endswith("s") and not word.endswith(("ss","is","us")):
        return word[:-1]
    return word


def words(text):
    ns={s["start"]:s for s in number_spans(text)}
    result=[]
    end=0
    for m in WORD.finditer(text):
        if m.start()<end:
            continue
        n=ns.get(m.start())
        if n:
            end=n["end"]
            result.append(Word("#"+str(n["value"]),m.start(),end))
        else:
            result.append(Word(lemma(m[0]),m.start(),m.end()))
    return result


def parts(tokens):
    # Only additive conjunctions split. Keep all conditional, negative and disjunctive words.
    result=[]; current=[]
    for w in tokens:
        if w.text in (",","and",".",";","?","!"):
            if current:
                result.append((tuple(current),w.text=="?"))
                current=[]
            elif w.text=="?" and result:
                result[-1]=result[-1][0],True
        else:
            current.append(w)
    if current:
        result.append((tuple(current),False))
    return result


def _literal(prompt,quote):
    if not isinstance(quote,str) or not quote.strip():
        return None
    quote=quote.strip().casefold().rstrip(".?!")
    if not quote or prompt.casefold().count(quote)!=1:
        return None
    i=prompt.casefold().index(quote)
    return i,i+len(quote)


def _list(prompt,annotation):
    span=_literal(prompt,annotation["choices_span"])
    if not span:
        return None
    text=prompt[slice(*span)].casefold()
    fields=[re.sub(r"^(?:a|an)\s+","",x.strip()) for x in re.split(r"\s*,\s*(?:or\s+)?|\s+or\s+",text)]
    if (len(fields)!=annotation["choices"] or len(set(fields))!=len(fields) or
            not all(re.fullmatch(r"[a-z]+(?:[ -][a-z]+){0,2}",s) for s in fields)):
        return None
    return span


def _marked(tokens, source, spans, fixed, nouns):
    result=[]
    for w in tokens:
        tag=next((r for r in ROLES if spans.get(r) and
                  (spans[r]["start"],spans[r]["end"])==(w.start,w.end)),None)
        if tag:
            key="$"+tag+("="+w.text[1:] if fixed.get(tag,True) else "")
        else:
            matches=[n for n in NOUNS if nouns.get(n)==w.text]
            key="@"+matches[0] if len(matches)==1 else w.text
        result.append(key)
    return result


def _positive(row):
    source=row["prompt"]
    a=row["annotation"]; spans=row.get("spans",{}); fixed=row.get("fixed",{})
    if not spans.get("slots"):
        return None
    enum=None if spans.get("choices") else _list(source,a)
    if not spans.get("choices") and not enum:
        return None
    tokens=words(source)
    typed={}
    for role in NOUNS:
        name=row.get("names",{}).get(role+"_noun","").strip()
        if re.fullmatch(r"[A-Za-z]+",name) and any(t.text==lemma(name) for t in tokens):
            typed[role]=lemma(name)
    patterns=[]
    evidence=[_literal(source,a[k+"_evidence"]) for k in GUARDS]
    for segment,is_question in parts(tokens):
        marks=_marked(segment,source,spans,fixed,typed)
        # Credit a complete teacher quotation contained in this segment. Across
        # several conjuncts, preserve the complete coupled wording as a guard.
        patterns.append([marks,is_question,0])
    guards=[]
    for i,loc in enumerate(evidence):
        if not loc:
            continue
        window=[w for w in tokens if loc[0]<=w.start and w.end<=loc[1]]
        cut=[w for w in window if w.text not in (",","and",".",";","?","!")]
        if len(cut)>=2:
            guards.append([_marked(cut,source,spans,fixed,typed),1<<i])
    if enum:
        cut=[w for w in tokens if enum[0]<=w.start and w.end<=enum[1] and w.text not in (",","and")]
        if not cut:
            return None
        # Named alternatives have a fixed cardinality visible in their complete source list.
        guards.append([[w.text for w in cut],16+a["choices"]])
    return typed,patterns,guards


def unresolved_alternative(text):
    """An embedded whether-question does not assert either of its alternatives.

    This count contract has no conditional/epistemic operator. Require continued
    abstention until a separate user reply supplies the missing condition.
    """
    return isinstance(text,str) and re.search(r"\bwhether\b",text,re.I) is not None


def enforce_asserted_scope(row):
    if not unresolved_alternative(row.get("prompt","")):
        return row
    return {**row,"qualified":False,"unasserted_scope":
            "An embedded whether-question leaves an alternative unasserted."}


def _model(rows):
    units={}; witnesses={}; enumerations={}; names=defaultdict(set); forbidden=set()
    vetoes=set(); pins=[]; full={}
    for row in rows:
        row=enforce_asserted_scope(row)
        if not row.get("qualified"):
            vetoes.add(_source_id(words(row["prompt"])))
            for g in GUARDS:
                if row["annotation"][g]:
                    continue
                span=_literal(row["prompt"],row["annotation"][g+"_evidence"])
                if span:
                    toks=tuple(w.text for w in words(row["prompt"][slice(*span)]) if w.text not in (",","and",".",";","?","!"))
                    if len(toks)>1:
                        forbidden.add(toks)
            continue
        compiled=_positive(row)
        if not compiled:
            continue
        named,patterns,guards=compiled
        numbers=number_spans(row["prompt"])
        # Only intervention-qualified operand occurrences may vary. Other
        # numerals can encode occupancy, ordinal labels or auxiliary limits.
        variable_starts = {span["start"] for role in ROLES
                           if (span := row.get("spans", {}).get(role))
                           and not row.get("fixed", {}).get(role, True)}
        restrictions = [[i, n["value"]] for i, n in enumerate(numbers) if n["start"] not in variable_starts]
        if restrictions: pins.append([_source_id(words(row["prompt"])),restrictions])
        full_id=_source_id(words(row["prompt"]))
        ports=[]; consistent=True
        for role in ROLES:
            bound=(row.get("spans") or {}).get(role)
            if bound:
                pos=next((i for i,n in enumerate(numbers) if n["start"]==bound["start"]),None)
                if pos is None: consistent=False;break
                ports.append(["number",pos])
            elif role=="choices" and (known:=_list(row["prompt"],row["annotation"])):
                ports.append(["list",row["annotation"]["choices"]])
            else: consistent=False;break
        if consistent:
            if full_id in full and full[full_id][0]!=ports: vetoes.add(full_id)
            else: full[full_id]=[ports,row["label_id"]]
        for k,name in named.items(): names[k].add(name)
        source=row["label_id"]
        for p,q,_ in patterns:
            units.setdefault((tuple(p),q),source)
        for p,g in guards:
            if g>=16:
                enumerations[tuple(p)]=g-16
            else:
                witnesses[(tuple(p),g)]=source
    return {"literal_pins":True,"names":{k:sorted(v) for k,v in names.items()},
            "units":[[list(p),q,s] for (p,q),s in sorted(units.items())],
            "guards":[[list(p),g,s] for (p,g),s in sorted(witnesses.items())],
            "lists":[[list(p),v] for p,v in sorted(enumerations.items())],
            "forbidden":[list(t) for t in sorted(forbidden)],"denied_sources":sorted(vetoes),"source_pins":pins,"full_sources":full}


def _source_id(tokens):
    return sha256("\x1f".join("$" if w.text[1:].isdigit() and w.text.startswith("#") else w.text for w in tokens).encode()).hexdigest()


def _variables(pattern,seg,inventory):
    entities={}; values={}
    for tag,w in zip(pattern,seg,strict=True):
        if tag.startswith("@"):
            key=tag[1:]
            if w.text not in inventory.get(key,()) or entities.setdefault(key,w.text)!=w.text:
                return None
        elif tag.startswith("$"):
            key,_,pin=tag[1:].partition("=")
            if not (w.text.startswith("#") and w.text[1:].isdigit()) or pin and pin!=w.text[1:]:
                return None
            val=(int(w.text[1:]),w.start,w.end)
            if key in values and val[0]!=values[key][0]:
                return None
            values[key]=val
        elif tag!=w.text:
            return None
    return entities,values


def _contains(pattern,seq):
    n=len(pattern)
    return any(seq[i:i+n]==pattern for i in range(len(seq)-n+1))


def _model_bytes(model):
    return zlib.compress(json.dumps(model,sort_keys=True,separators=(",",":")).encode(),9)


class ScopeModel:
    def __init__(self,model):
        self.evidence_ids=set(model.get("evidence_ids",()))
        self.literal_pins=bool(model.get("literal_pins"))
        self.full_sources=model.get("full_sources",{})
        self.cardinals=model.get("cardinals",[])
        self.denied=set(model.get("denied_sources",()))
        self.source_pins=defaultdict(list)
        for key,rep in model.get("source_pins",[]):self.source_pins[key].extend(rep)
        self.lexical=None
        if "lexical" in model:
            from moc_count_scope_classifier import LexicalScope
            self.lexical=LexicalScope(model["lexical"])
        self.names={r:set(v) for r,v in model["names"].items()}
        self.by_length=defaultdict(list)
        for pat,q,s in model["units"]:
            self.by_length[len(pat),q].append((pat,s))
        self.guards=model["guards"]; self.lists=model["lists"]
        self.forbidden=model["forbidden"]

    def predict(self,prompt):
        return self._read(prompt, proposal=False)

    def nominate(self,prompt):
        result=self._read(prompt, proposal=True)
        if result and result[1]["kind"]=="learned_count_scope_classifier":
            return result
        return None

    def veto(self,key,counts,flat):
        pins=self.source_pins.get(key,())
        return (key in self.denied or any(i>=len(counts) or counts[i]!=v for i,v in pins)
                or (not (self.literal_pins and key in self.full_sources) and any(_contains(f,flat) for f in self.forbidden)))

    def permits_new_reading(self,prompt):
        tokens=words(prompt)
        key=_source_id(tokens)
        if key in self.full_sources:return False
        counts=[int(w.text[1:]) for w in tokens if w.text.startswith("#") and w.text[1:].isdigit()]
        flat=[w.text for seg,_ in parts(tokens) for w in seg]
        return not self.veto(key,counts,flat)

    def consistent_cardinal(self,dims,flat):
        for constraint in self.cardinals:
            role=constraint["role"]; cue=constraint["cue"]; size=len(cue)
            for i in range(len(flat)-size):
                if (flat[i:i+size]==cue and flat[i+size] in self.names.get(role,())
                        and getattr(dims,role)!=constraint["value"]):
                    return False
        return True

    def _read(self,prompt, *, proposal):
        if not isinstance(prompt,str) or len(prompt)>650 or not number_spans(prompt):return None
        tokens=words(prompt)
        key=_source_id(tokens)
        counts=[int(w.text[1:]) for w in tokens if w.text.startswith("#") and w.text[1:].isdigit()]
        flat=[w.text for seg,_ in parts(tokens) for w in seg]
        if self.veto(key,counts,flat):return None
        source=self.full_sources.get(key)
        resolved=None
        if source and not self.literal_pins:
            # A legacy record omitted fixed non-operand values. Its clause
            # patterns retain those literals and can still prove this reading.
            port_indices={index for kind,index in source[0] if kind=="number"}
            if set(range(len(counts)))-port_indices:
                source=None
        if source:
            ports,teacher_id=source; spans=number_spans(prompt); vals={}
            for role,(mode,v) in zip(ROLES,ports,strict=True):
                if mode=="number":
                    if v>=len(spans):return None
                    n=spans[v];vals[role]={"value":n["value"],"source":n["text"],"start":n["start"],"end":n["end"]}
                else:
                    vals[role]={"value":v,"source":"grounded list of named alternatives"}
            try:dims=Dimensions(vals["choices"]["value"],vals["slots"]["value"])
            except ValueError:return None
            resolved=dims,{"kind":"learned_count_scope","target_contract_id":contract_id(CONTRACT),
                           "verified_guards":{k:teacher_id for k in GUARDS},"clauses":[teacher_id],
                           "proof":"complete verified statement set",**vals}
        if not resolved: resolved=self.compose(prompt)
        if not resolved and proposal and self.lexical: resolved=self.lexical.predict(prompt)
        if resolved:
            resolved[1]["target_contract_id"]=contract_id(CONTRACT)
            if not self.consistent_cardinal(resolved[0],flat):return None
        return resolved

    def compose(self,prompt):
        if not isinstance(prompt,str) or len(prompt)>650 or not number_spans(prompt):
            return None
        tokens=words(prompt); segments=parts(tokens)
        if not 1<=len(segments)<=24 or sum(q for _,q in segments)!=1:
            return None
        seq=[w for seg,_ in segments for w in seg]
        all_words=[w.text for w in seq]
        if any(_contains(f,all_words) for f in self.forbidden):
            return None
        states=[({}, {}, [])]
        for seg,q in segments:
            readings=[]
            for pat,src in self.by_length.get((len(seg),q),()):
                bound=_variables(pat,seg,self.names)
                if bound is not None:
                    readings.append((*bound,src))
            if not readings: return None
            unique={}
            for entities,values,used in states:
                for names,vals,src in readings:
                    if (any(k in entities and entities[k]!=v for k,v in names.items()) or
                            any(k in values and values[k][0]!=v[0] for k,v in vals.items())):
                        continue
                    combined=entities|names; operands=values|vals
                    key=(tuple(sorted(combined.items())),tuple(sorted(operands.items())))
                    unique.setdefault(key,(combined,operands,[*used,src]))
            if not unique or len(unique)>MAX_ALTERNATIVES: return None
            states=list(unique.values())
        results={}
        for entities,values,used in states:
            # Numeric witnesses match the role and, where applicable, its initial pin.
            matched={}
            for pattern,bit,source in self.guards:
                for i in range(len(seq)-len(pattern)+1):
                    window=seq[i:i+len(pattern)]
                    reading=_variables(pattern,window,self.names)
                    if reading is None: continue
                    nouns,nums=reading
                    if all(entities.get(k)==v for k,v in nouns.items()) and all(
                            k in values and values[k][0]==v[0] for k,v in nums.items()):
                        matched.setdefault(bit,source); break
            if set(matched)!={1,2,4,8}: continue
            if "choices" not in values:
                hits=[(n,seq[i].start,seq[i+len(p)-1].end) for p,n in self.lists
                      for i in range(len(seq)-len(p)+1) if all_words[i:i+len(p)]==p]
                if len(hits)!=1: continue
                values=values|{"choices":hits[0]}
            if set(values)!=set(ROLES): continue
            try: dims=Dimensions(values["choices"][0],values["slots"][0])
            except ValueError: continue
            details={k:{"value":v,"start":a,"end":b,"source":prompt[a:b]} for k,(v,a,b) in values.items()}
            results[dims]=(dims,{"kind":"learned_count_scope","target_contract_id":contract_id(CONTRACT),
                                 "clauses":used,"verified_guards":{GUARDS[k.bit_length()-1]:v for k,v in matched.items()},
                                 "entity_roles":entities,**details})
        return next(iter(results.values())) if len(results)==1 else None


def _contract(slot):
    return {"domain":"basic_math","operation":"select_ordered_count_applicability",
            "policy":FORMAT,"generation":slot}


def _latest(store):
    if not store.lookup_execution(_contract(0)):
        return None
    lo,hi=0,1
    while store.lookup_execution(_contract(hi)):
        lo,hi=hi,hi*2
    while hi>lo+1:
        mid=(lo+hi)//2
        if store.lookup_execution(_contract(mid)): lo=mid
        else: hi=mid
    return lo,store.lookup_execution(_contract(lo))["program"]


@lru_cache(maxsize=3)
def _load(payload):
    raw=b85decode(payload)
    decoder=zlib.decompressobj()
    retr=decoder.decompress(raw,8_000_000)
    if not decoder.eof or decoder.unused_data: raise ValueError("Invalid applicability model")
    return ScopeModel(json.loads(retr))


def inspect_scope(store,prompt):
    if not isinstance(prompt,str) or len(prompt)>650:return None
    import sys
    _clf = sys.modules.get("moc_count_scope_classifier")
    _unpatched = (_clf is None
                  or getattr(getattr(_clf.LexicalScope, "predict", None), "__module__", "")
                  == "moc_count_scope_classifier")
    from moc_native_counting import lib as _cnt_lib, store_is_native_ready, take_json, to_json_bytes
    if _unpatched and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        req = {"action": "inspect_scope", "prompt": prompt}
        rc = _cnt_lib().anpm_count_scope_parse(
            str(store.path).encode("utf-8"), to_json_bytes(req), _C.byref(out)
        )
        if rc == 0:
            return None
        if rc == 1 and out.value:
            d = take_json(out)
            dims = Dimensions(int(d["choices"]), int(d["slots"])) if d["choices"] is not None else None
            return dims, d["evidence"]
    if unresolved_alternative(prompt):return None
    # Both inputs can be represented without any numeral. A fixed-arity
    # constructor and an explicitly listed alphabet still bind two cardinalities.
    if not number_spans(prompt):
        from moc_count_set_language import lookup as named_operands
        possible=named_operands(store,prompt)
        if not possible:return None
        previous=_latest(store)
        if previous is None:return None
        authority=_load(previous[1][1])
        flat=[w.text for seg,_ in parts(words(prompt)) for w in seg]
        return possible if authority.permits_new_reading(prompt) and authority.consistent_cardinal(possible[0],flat) else None
    pair=_latest(store)
    if pair is None: return None
    generation,program=pair
    if len(program)!=2 or program[0]!=FORMAT: return None
    model=_load(program[1])
    decision=model.predict(prompt)
    if decision:
        decision[1].update(rule_id=contract_id(_contract(generation)),generation=generation)
        return decision
    from moc_count_predicate_store import lookup as read_predicates
    if model.permits_new_reading(prompt):
        from moc_count_math_language import lookup as read_constructors
        composed=read_constructors(store,prompt)
        if not composed:
            from moc_count_set_language import lookup as read_sets
            composed=read_sets(store,prompt)
        if not composed:
            from moc_count_code_domain import lookup as read_credentials
            composed=read_credentials(store,prompt)
        if not composed:composed=read_predicates(store,prompt)
        if not composed:
            from moc_count_tiles import lookup as read_assertions
            composed=read_assertions(store,prompt)
        if not composed:
            from moc_count_finite_relations import lookup as read_finite
            composed=read_finite(store,prompt)
        if not composed:
            from moc_count_relational_store import lookup as read_relations
            composed=read_relations(store,prompt)
        if not composed:
            from moc_count_sequence import lookup as read_sequence
            composed=read_sequence(store,prompt)
        if not composed:
            from moc_count_narratives import lookup as read_stories
            composed=read_stories(store,prompt,model)
        if composed and model.consistent_cardinal(composed[0],[w.text for seg,_ in parts(words(prompt)) for w in seg]):
            return composed
    nomination=model.nominate(prompt)
    if nomination:
        details={**nomination[1],"rule_id":contract_id(_contract(generation)),"generation":generation,
                 "authority":"nomination_only","reason":"Lexical similarity does not establish the required conditions."}
        return None,details
    return None


def bind_scope(store,prompt):
    decision=inspect_scope(store,prompt)
    return decision if decision is not None and decision[0] is not None else None


AUTHORITY={"domain":"basic_math","operation":"ordered_count_router_authority","policy":"direct-scope-evidence-v1"}


def record_authority(store,evidence):
    # The code enforces the same requirement in an empty or historical store.
    # The checkpoint tells operators why scope proposals cannot authorize a numerical answer.
    prior=store.lookup_execution(AUTHORITY)
    if prior:
        return contract_id(AUTHORITY)
    store.admit(AUTHORITY,["complete-source-or-verified-composition.v1","lexical-nomination-only.v1"],evidence)
    return contract_id(AUTHORITY)


def _correct(found,row):
    if not found:
        return not row["qualified"]
    a=row["annotation"]
    return bool(row["qualified"] and (found[0].choices,found[0].slots)==(a["choices"],a["slots"]))


def lexical_qualification(rows,hints,role_records,validation):
    from moc_count_scope_classifier import LexicalScope,build,SETTINGS
    settings=[
        ("strict",SETTINGS),
        ("medium",dict(SETTINGS,unit=.32,guard=.44,role=.24,unknown_fraction=.34)),
        ("broad",dict(SETTINGS,unit=.23,guard=.40,role=.17,unknown_fraction=.44)),
        ("widest",dict(SETTINGS,unit=.17,guard=.37,role=.10,unknown_fraction=.5))]
    full_data=build(rows,hints,role_records)
    groups=sorted({r["source_group"] for r in rows if r["qualified"] and r.get("source_group")})
    folds=[]
    if len(groups)>=3:
        for i in range(3):
            held=set(groups[i::3])
            training=[r for r in rows if r.get("source_group") not in held]
            scoring=[r for r in rows if r.get("source_group") in held]
            held_text={r["prompt"] for r in scoring}
            prior=[r for r in role_records if r["prompt"] not in held_text]
            folds.append((build(training,hints,prior),scoring))
    candidates=[]
    for name,config in settings:
        data={**full_data,"settings":config}
        full=LexicalScope(data)
        errors=[]; hits=[];external=0
        for r in [*rows,*validation]:
            hit=full.predict(r["prompt"])
            if hit and not _correct(hit,r): errors.append(r["label_id"])
        for i,(partial,scoring) in enumerate(folds):
            partial_model=LexicalScope({**partial,"settings":config})
            for r in scoring:
                hit=partial_model.predict(r["prompt"])
                if hit: hits.append({"source":r["label_id"],"fold":i,"correct":_correct(hit,r)})
        external=sum(1 for r in validation if r["qualified"] and (h:=full.predict(r["prompt"])) and _correct(h,r))
        right=sum(x["correct"] for x in hits)
        candidates.append((data,{"setting":name,"cross_source_correct":right,"cross_source_hits":len(hits),
            "external_transfer":external,"wrong":errors,"folds":hits,
            "qualified":not errors and right>0 and right==len(hits)}))
    valid=[p for p in candidates if p[1]["qualified"]]
    # Rank on grouped internal transfer only; external checks can veto but never improve the rank.
    winner=max(valid,key=lambda q:q[1]["cross_source_correct"]) if valid else max(candidates,key=lambda q:q[1]["cross_source_correct"])
    best={**winner[1],"candidates":[v for _,v in candidates]}
    return (winner[0] if best["qualified"] else None),best


def publish(store,rows, *, validation=(), hints=(), role_records=(), cardinals=()):
    from moc_router_cycle import _lock
    graph_record=store.lookup_execution(CONTRACT) or {}
    if not graph_record.get("numeric_qualified") or graph_record.get("graph")!=graph():
        return {"decision":"withheld","reason":"The qualified numerical graph is missing."}
    model=_model(rows)
    model["cardinals"]=[{"role":d["role"],"cue":[w.text for w in words(d["cue"])],"value":d["value"]}
                        for d in cardinals]
    model["evidence_ids"]=sorted({r["label_id"] for r in rows})
    lexical,transfer=lexical_qualification(rows,hints,role_records,validation)
    if lexical:
        model["lexical"]=lexical
    predictor=ScopeModel(model)
    negatives=[r for r in [*rows,*validation] if not r["qualified"]]
    positives=[r for r in [*rows,*validation] if r["qualified"]]
    bad=[];correct=0
    for r in [*positives,*negatives]:
        found=predictor.predict(r["prompt"])
        if found:
            if not _correct(found,r):
                bad.append(r["label_id"])
            else: correct+=1
    if bad or len(negatives)<3 or correct<2:
        return {"decision":"withheld","wrong":bad,"correct":correct,"negatives":len(negatives),"lexical":transfer}
    blob=_model_bytes(model)
    program=[FORMAT,b85encode(blob).decode()]
    with _lock(store.path/"count-scope-evidence"/"publish.lock"):
        pair=_latest(store)
        if pair and pair[1]==program:
            return {"decision":"verified","generation":pair[0],"bytes":len(blob),"lexical":transfer}
        if pair:
            previous=_load(pair[1][1])
            if not previous.evidence_ids.issubset(model["evidence_ids"]):
                return {"decision":"withheld","reason":"A newer generation contains additional observations.","lexical":transfer}
            lost=[r["label_id"] for r in positives if previous.predict(r["prompt"]) and not predictor.predict(r["prompt"])]
            if lost:
                return {"decision":"withheld","reason":"Existing coverage regressed.","lost":lost,"lexical":transfer}
        slot=pair[0]+1 if pair else 0
        target=_contract(slot)
        store.admit(target,program,{"teacher_request_id":positives[0]["label_id"],
            "proof":"Independent scope annotations, numerical checks and boundary calibration.",
            "source_digest":sha256(_model_bytes(sorted(r["label_id"] for r in rows))).hexdigest(),
            "correct":correct,"negatives":len(negatives)})
    return {"decision":"admitted","generation":slot,"bytes":len(blob),"correct":correct,
            "negatives":len(negatives),"lexical":transfer}
