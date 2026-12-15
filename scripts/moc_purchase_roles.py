"""Compile signed purchase-role examples into complete, composable sentence readers."""
from base64 import b85decode,b85encode
import binascii
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from itertools import permutations
import json
import re
import zlib

from moc_induced_grounding import VALUES, SMALL, TENS

# Share the complete ordinary English 0–99 inventory with numerical grounding.
_WORDS=VALUES | {ten+' '+w:VALUES[ten]+VALUES[w] for ten in TENS for w in SMALL[1:10]}
from moc_context_links import contract_id
from moc_receipt_algebra import run
import moc_purchase_units as units

VERSION="two-item-role-constructions.v1"
PORTS=("total","known_quantity","known_unit_price","unknown_quantity")
PHYSICAL=("known_quantity","unknown_quantity","known_unit_price","total")
SCALARS={"T":"total","K":"known_quantity","P":"known_unit_price","U":"unknown_quantity"}
MENTIONS={"A":("known","quantity"),"B":("unknown","quantity"),"C":("known","unit_price"),"D":("unknown","goal")}
TOKEN=re.compile(r"[0-9]+(?:\.[0-9]+)?|[A-Za-z]+|[^\s]")
PUNCT={".","!","?",";"}

def key(generation=0):
    return dict(domain="basic_economics",operation="bind_two_item_receipt_roles",policy=VERSION,generation=generation)

def tokens(s):
    return [(m[0].casefold().replace("’","'"),m.start(),m.end()) for m in TOKEN.finditer(s)]

def normalized(words):
    return tuple(t[0] for t in words)

def stem(w):
    if w.endswith("ies") and len(w)>4:return w[:-3]+"y"
    if re.search(r"(?:ch|sh|x|ss|zz)es$",w):return w[:-2]
    if w.endswith("s") and not w.endswith(("ss","us","is")) and len(w)>2:return w[:-1]
    return w

def _span(row,span):
    a,b=span['start'],span['end']
    if not (type(a) is int and type(b) is int and 0<=a<b<=len(row) and row[a:b]==span["text"]):
        raise ValueError("Teacher span does not identify the quoted text.")
    return a,b

def _chunks(ts):
    """Treat clause-final question punctuation as part of its semantic framing."""
    chunks=[];part=[]
    for t in ts:
        if t[0] in PUNCT:
            if part:chunks.append((part,t[0]=="?"));part=[]
        else:part.append(t)
    if part:chunks.append((part,False))
    return chunks

def _item_relation(a,b):
    """Keep each complete entity phrase, including licensed rearrangements and function words."""
    ls=tuple(stem(t[0]) for t in tokens(a));rs=tuple(stem(t[0]) for t in tokens(b))
    # A product's singular and plural names denote the same named item.
    if ls==rs:return None
    pairs=[]
    for j,v in enumerate(rs):
        idx=[i for i,w in enumerate(ls) if w==v]
        if len(idx)!=1:return None
        pairs.append(idx[0])
    if len(set(pairs))!=len(rs):return None
    fixed={str(i):v for i,v in enumerate(ls) if i not in pairs}
    if any(w not in {"of","the","a","an"} for w in fixed.values()):return None
    return [len(ls),pairs,fixed]

def _signed_head(row,kind,a,b):
    left=tuple(stem(w[0]) for w in tokens(a));right=tuple(stem(w[0]) for w in tokens(b))
    if len(right)!=1 or not 2<=len(left)<=5:return None
    if "of" in left:
        # In a quantity of containers the head denotes the purchasable
        # packaging. Its contents cannot replace that unit in this graph.
        h=left.index("of")-1
        if h<0:return None
        fixed={str(i):x for i,x in enumerate(left) if x in ("of","the","a","an")}
    else:h=len(left)-1;fixed={}
    if right[0]!=left[h]:return None
    for r in row.get("referents",()):
        src=r.get("source");dst=r.get("target")
        if isinstance(src,dict):src=src.get("text")
        if isinstance(dst,dict):dst=dst.get("text")
        if (r.get("kind")==kind and r.get("relation")=="unique_head" and isinstance(src,str) and isinstance(dst,str)
            and src.casefold()==a.casefold() and dst.casefold()==b.casefold() and len(set(r.get("evidence",())))>=2):
            return [len(left),[h],fixed]
    return None

def same_name(a,b,relations):
    ls=tuple(stem(x[0]) for x in tokens(a));rs=tuple(stem(x[0]) for x in tokens(b))
    if ls==rs:return True
    return any(len(ls)==size and all(ls[int(i)]==v for i,v in fixed.items()) and
               tuple(ls[i] for i in indices)==rs for size,indices,fixed in relations)

def _source_templates(row, learned=None):
    if row.get("qualified") is not True or row.get("scope")!="two_line_no_adjustments" or row.get("goal")!="unknown_unit_price":
        raise ValueError("Unqualified teaching source.")
    q=row["prompt"];roles=[]
    if row.get("source_id")!=sha256(q.encode()).hexdigest() or not row.get('teacher_id') or not row.get('evidence'):
        raise ValueError("Missing teaching provenance.")
    relations=[]
    learned={} if learned is None else learned
    currency=units.denominations(row)
    amount_markers=set()
    if currency:learned['denominations']=currency
    for marker,name in SCALARS.items():
        a,b=_span(q,row["ports"][name])
        field=row["ports"][name]
        if marker in ("P","T") and "unit_scale" in field and not field["text"].startswith("$"):
            amount_markers.add("@"+marker)
        # A currency symbol is a terminal. Retain it irrespective of whether
        # the teacher included it in the numeral span.
        while a<b and (q[a]=="$" or q[a].isspace()):a+=1
        if a>=b:raise ValueError("Empty amount.")
        roles.append((a,b,"@"+marker))
    for marker,(kind,where) in MENTIONS.items():
        a,b=_span(q,row["items"][kind][where]);roles.append((a,b,"@"+marker))
    for kind,where in (("known","unit_price"),("unknown","goal")):
        pair=row["items"][kind]
        term=pair["quantity"]["text"];reference=pair[where]["text"]
        relationship=units.signed_reference(row,kind,term,reference)
        if relationship:
            if "container" in relationship:
                a,b=_span(q,relationship['container'])
                roles.append((a,b,"@E"))
                learned["container_links"]=[relationship["link"]]
            if "inflection" in relationship:
                inflected,word=relationship["inflection"]
                learned.setdefault("item_inflections",{})[inflected]=word
            continue
        value=_item_relation(term,reference) or _signed_head(row,kind,term,reference)
        if value:relations.append(value)
        if not same_name(pair["quantity"]["text"],pair[where]["text"],relations):
            raise ValueError("Item mentions disagree or have no licensed nominal relation.")
    for actor in row.get("actors",[]):
        if actor.get("kind") not in ("buyer","seller") or len(set(actor.get("witnesses",[])))<2:
            continue
        a,b=_span(q,actor)
        if not 1<=len(tokens(actor["text"]))<=3:continue
        roles.append((a,b,"@S"+actor["kind"]))
    roles.sort()
    assembled=[]
    for a,b,m in roles:
        if assembled and (a,b)==assembled[-1][:2]:
            current=assembled[-1][2]
            if {m,current} not in ({"@A","@C"},{"@B","@D"}):raise ValueError("Contradictory roles on one span.")
            assembled[-1]=(a,b,"@AC" if m in ("@A","@C") else "@BD")
        else:assembled.append((a,b,m))
    if any(r[0]<l[1] for l,r in zip(assembled,assembled[1:])):raise ValueError("Overlapping fields.")
    at=0;tagged=[]
    for a,b,m in assembled:
        tagged+=tokens(q[at:a])
        if m in amount_markers:tagged.append(("$",0,0))
        tagged.append((m,0,0));at=b
    tagged+=tokens(q[at:])
    parts=[]
    for ts,question in _chunks(tagged):
        seq=normalized(ts)
        if not any(x.startswith("@") for x in seq):raise ValueError("Unsupported independent background statement.")
        local={}
        canon=[]
        for w in seq:
            side=0 if w in ("@A","@K","@AC") else 1 if w in ("@B","@U","@BD") else None
            if side is not None:
                i=local.setdefault(side,len(local))
                alias="C" if w=="@AC" else "D" if w=="@BD" else ""
                w=("@Q" if w in ("@K","@U") else "@I")+str(i)+alias
            canon.append(w)
        # A quantity is bound to a named line. Distinct line owners are
        # determined by name from the completed quantity, unit and question.
        if any((f"@Q{i}" in canon)!=any(x.startswith(f"@I{i}") for x in canon) for i in range(len(local))):
            raise ValueError("Quantity and item occupy separate sentences.")
        parts.append([bool(question),canon])
    return parts,relations

def _check_graph(store,key_):
    from moc_receipt_equation import VERSION as equation_version
    v=store.lookup_execution(key_) or {}
    if not isinstance(v,dict):return None
    prog=v.get("program") or []
    if not isinstance(prog,(list,tuple)) or len(prog)!=2 or prog[0]!=equation_version or not isinstance(prog[1],str):return None
    return _graph_contents(prog[1])

@lru_cache(maxsize=8)
def _graph_contents(payload):
    if not payload.isascii() or len(payload)>36000:return None
    dec=zlib.decompressobj();raw=dec.decompress(b85decode(payload),24576)
    if dec.unused_data or dec.unconsumed_tail or not dec.eof:return None
    frame=json.loads(raw)
    if not isinstance(frame,dict) or not isinstance(frame.get("program"),str) or len(frame["program"])!=14:return None
    code=bytes.fromhex(frame["program"])
    from moc_teacher_graph import FUNCTION
    # Interpret the postfix instructions symbolically. A physical argument
    # permutation is recovered from the admitted AST, not from numeric guesses.
    seq=[]
    for v in code:
        if v in range(4):seq.append(v)
        elif 32<=v<36 and len(seq)>=2:
            b=seq.pop();a=seq.pop();seq.append((tuple(FUNCTION)[v-32],a,b))
        else:return None
    if len(seq)!=1:return None
    try:
        div,(sub,t,(mul,x,y)),u=seq[0];k=frame['known']
        if div!='divide' or sub!='subtract' or mul!='multiply' or frame['asked']!=u or k not in (x,y):return None
        p=y if x==k else x
        if {k,u,p,t}!={0,1,2,3}:return None
    except (ValueError,TypeError,KeyError):return None
    physical=dict(zip((k,u,p,t),PHYSICAL,strict=True))
    return code,tuple(physical[i] for i in range(4))

def number_value(text,quantity):
    text=text.lower().strip()
    if quantity and text.replace("-"," ") in _WORDS:return _WORDS[text.replace("-"," ")]
    if not re.fullmatch(r"\d{1,9}"+("" if quantity else r"(?:\.\d{1,2})?"),text):return None
    if len(text)>1 and text[0]=='0' and text[1]!='.':return None
    return int(text) if quantity else text

def bridges(seq):
    pattern=[];gaps=[[]]
    for atom in seq:
        if atom.startswith("@"):
            pattern.append(atom);gaps.append([])
        else:gaps[-1].append(atom)
    return tuple(pattern),tuple(tuple(g) for g in gaps)

def _fragment(ts,prompt):
    a,b=ts[0][1],ts[-1][2]
    return dict(start=a,end=b,text=prompt[a:b])

class Reader:
    def __init__(self,model):
        self.model=model;self.patterns=defaultdict(list);self.grammar=set()
        # Each stage matches material between two adjacent typed fields. Mixing
        # witnesses requires the identical sequence of typed fields in a full
        # source sentence; both named-quantity relationships remain observable.
        groups=defaultdict(list)
        for sid,question,seq in model["sentences"]:
            fields,segments=bridges(seq)
            groups[question,fields].append((sid,segments))
            for gap in segments:self.grammar.update(gap)
        for (question,fields),items in groups.items():
            choices=[{} for _ in range(len(fields)+1)]
            for sid,gaps in items:
                for i,words in enumerate(gaps):choices[i].setdefault(words,sid)
            # Independent positive frames sometimes share a grammatical head
            # between two alternatives. Recombine the witnessed prefix and
            # suffix on that head, preserving its exact position and field
            # signature. Never drop or add an unsupported condition.
            from difflib import SequenceMatcher
            for gap in choices:
                original=list(gap.items())
                if len(original)>48:continue
                for j,(left,lid) in enumerate(original):
                    for right,rid in original[j+1:]:
                        if lid==rid or not left or not right:continue
                        for a,b,length in SequenceMatcher(None,left,right,autojunk=False).get_matching_blocks():
                            if length<1 or not a or not b or a+length>=len(left) or b+length>=len(right):continue
                            # Two-sided nonempty contexts anchor both alternatives.
                            one=left[:a+length]+right[b+length:]
                            two=right[:b+length]+left[a+length:]
                            gap.setdefault(one,(lid,rid));gap.setdefault(two,(lid,rid))
            self.patterns[question].append((fields,choices))
        self.relations=model["relations"]
        self.code=bytes.fromhex(model["code"])
        self.operand_order=model["operand_order"]
        self.buyer_types=None
        if model.get("buyer_types"):
            from moc_purchase_types import BuyerTypes
            self.buyer_types=BuyerTypes(model)
        self.max_tokens=170
        self.actor_mentions = {
            normalized(tokens(raw)) for raw in model.get("actors_exact", ())
        }
        self.semantics=None
        if model.get("semantics"):
            from moc_purchase_semantics import prepare
            self.semantics=prepare(model)
        if model.get("fact_chart"):
            from moc_purchase_fact_chart import Chart
            self.chart=Chart(model)
        else:self.chart=None

    def tokens(self,prompt):
        return units.normalize_money(tokens(prompt),prompt,self.model.get("denominations",{}))

    def measures(self,prompt):
        return units.measures(self.tokens(prompt),prompt)

    def compatible_item(self,name,reference,container=None):
        return units.matches(name,reference,container,self.model)

    def accept_item(self,ts):
        if not 1<=len(ts)<=5:return False
        words=normalized(ts)
        if any(not v.isascii() or not v.isalpha() or len(v)>40 or v in _WORDS for v in words):return False
        # A single opaque name is allowed only if its other mention agrees.
        # Known framing words cannot be hidden inside it. A compound can carry
        # the function word from a signed nominal rearrangement, in its slot.
        fixed={int(i):v for n,perm,m in self.relations if n==len(words) for i,v in m.items()}
        for link in self.model.get("container_links",()):
            for i in range(1,len(words)-len(link)):
                if tuple(link)==words[i:i+len(link)]:
                    fixed.update({i+j:w for j,w in enumerate(link)})
        return all(w not in self.grammar or fixed.get(i)==w for i,w in enumerate(words))

    def accept_actor(self,atoms,prompt):
        from moc_count_meaning import POLARITY, UNIVERSAL, MODALS
        originals=[prompt[t[1]:t[2]] for t in atoms]
        lower=tuple(word.lower() for word in originals)
        if any(not w.isalpha() or w in POLARITY|UNIVERSAL|MODALS for w in lower):return False
        if lower in self.actor_mentions:
            return True
        if len(lower)==1:
            return bool(re.fullmatch(r"[A-Z][a-z]{1,24}",originals[0]) and lower[0] not in self.grammar and
                lower[0] not in ("nobody","everybody","everyone","nothing","someone","neither","both","none","anybody","anyone","only","unless"))
        return (2<=len(lower)<=3 and lower[0] in ("the","a","an")
                and " ".join(lower[1:]) in self.model.get("actors_nouns",()))

    def parse_sentence(self,ts,question,prompt,*,prefix=False):
        seq=normalized(ts);out=[]
        for fields,gaps in self.patterns.get(question,()):
            def step(i,pos,bindings,proofs):
                for gap,witness in gaps[i].items():
                    witnesses=list(witness) if isinstance(witness,tuple) else [witness]
                    begin=pos+len(gap)
                    if seq[pos:begin]!=gap:continue
                    if i==len(fields):
                        if begin==len(ts) or prefix:
                            # Do not combine another named customer's order
                            # with an explicit first-person receipt. A subject
                            # is evidence-bearing even when its template was
                            # learned literally, without actor expansion.
                            if "Sbuyer" not in bindings and seq[0] in ("i","we") and any(k=="T" or k.startswith("Q") for k in bindings):
                                bindings=bindings|{"Sbuyer":_fragment(ts[:1],prompt)}
                            out.append((begin,bindings,proofs+witnesses) if prefix else (bindings,proofs+witnesses))
                        continue
                    marker=fields[i][1:]
                    if begin>=len(ts):continue
                    if marker.startswith("S"):
                        for end in range(begin+1,min(len(ts),begin+3)+1):
                            atoms=ts[begin:end]
                            accepted=self.accept_actor(atoms,prompt)
                            typed=None
                            if not accepted and self.buyer_types and marker=="Sbuyer" and begin==0:
                                typed=self.buyer_types.recognize(atoms,seq[end:],prompt)
                            if accepted or typed:
                                actor=_fragment(atoms,prompt)
                                if typed:actor["buyer_type"]=typed
                                previous=bindings.get(marker)
                                if previous and actor['text'].casefold()!=previous['text'].casefold():
                                    continue
                                step(i+1,end,bindings|{marker:actor},proofs+witnesses)
                    elif marker.startswith("I") or marker in ("C","D","E"):
                        for end in range(begin+1,min(len(ts),begin+5)+1):
                            atoms=ts[begin:end]
                            if not self.accept_item(atoms):continue
                            span=_fragment(atoms,prompt)
                            nxt=bindings|{marker[:2] if marker.startswith("I") else marker:span}
                            if marker.startswith("I") and len(marker)==3:nxt[marker[-1]]=span
                            step(i+1,end,nxt,proofs+witnesses)
                    else:
                        quantity=marker.startswith("Q")
                        for end in range(begin+1,min(len(ts),begin+(3 if quantity else 1))+1):
                            span=_fragment(ts[begin:end],prompt)
                            val=number_value(span['text'] if quantity else ts[begin][0],quantity)
                            if val is None or Fraction(val)<=0:continue
                            if not quantity and begin>0 and ts[begin-1][0]=="$":span=_fragment(ts[begin-1:end],prompt)
                            step(i+1,end,bindings|{marker:dict(span,value=val)},proofs+witnesses)
            step(0,0,{},[])
        return out

    def read(self,prompt):
        if not isinstance(prompt,str) or not 10<=len(prompt)<=1000:return None
        ts=self.tokens(prompt)
        if len(ts)>self.max_tokens:return None
        sections=_chunks(ts)
        if not 1<=len(sections)<=8:return None
        if self.buyer_types and not self.buyer_types.subjects_agree(self,sections,prompt):
            return None
        choices=[self.parse_sentence(sent,flag,prompt) for sent,flag in sections]
        if not all(choices) and self.chart:
            choices=[old or self.chart.parse(sent,flag,prompt) for old,(sent,flag) in zip(choices,sections)]
        if all(choices):return self._join(choices)
        if self.semantics is None:return None
        from moc_purchase_semantics import propose
        candidates=propose(self,self.semantics,prompt)
        if not candidates:return None
        # Independently check candidate spans and amounts against the
        # original source. The neural teacher supplies neither here.
        measures={(kind,_span(prompt,item)):Fraction(item["value"])
                  for kind,item in units.measures(ts,prompt)}
        valid=[]
        for fields,proofs in candidates:
            if not {"Q0","I0","Q1","I1","C","D","P","T"}.issubset(fields):
                continue
            spans={name:_span(prompt,span) for name,span in fields.items()}
            numeric={"Q0":"quantity","Q1":"quantity","P":"money","T":"money"}
            if len({spans[k] for k in numeric})!=4:
                continue
            if any(measures.get((kind,spans[k]))!=Fraction(fields[k]["value"])
                   for k,kind in numeric.items()):
                continue
            valid.append((fields,list(proofs)))
        result=self._join([valid])
        if result:result[1].update(reader="semantic_relations",semantic_relations=True)
        return result

    def _join(self,choices):
        out={}
        assignments=set()
        def combine(i,facts,lines,proofs,actors):
            if i==len(choices):
                if set(facts)-{"E"}!={"P","T","C","D"} or len(lines)!=2:return
                package=facts.get("E",{}).get("text")
                known=[l for l in lines if self.compatible_item(l[1]['text'],facts['C']['text'],package)]
                unknown=[l for l in lines if self.compatible_item(l[1]['text'],facts['D']['text'])]
                if len(known)!=1 or len(unknown)!=1 or known==unknown:return
                k,u=known[0],unknown[0]
                ports=dict(total=facts['T'],known_unit_price=facts['P'],known_quantity=k[0],unknown_quantity=u[0])
                items=dict(known=dict(quantity=k[1],unit_price=facts['C']),unknown=dict(quantity=u[1],goal=facts['D']))
                # Several derivations can share one binding. Distinct valid
                # role assignments, even when equally priced, require deferral.
                signatures=[ports[n] for n in PORTS]+[t for x in items.values() for t in x.values()]
                if package:signatures.append(facts["E"])
                result=tuple((s["start"],s["end"]) for s in signatures)
                assignments.add(result)
                # A price that is infeasible or not an exact cent must not
                # silently resolve a competing assignment of ownership.
                values=[Fraction(ports[n]["value"]) for n in self.operand_order]
                cents=100*run(self.code,values)
                if cents.denominator!=1 or cents<0:return
                out[result]=int(cents),dict(kind="learned_purchase_roles",ports=ports,items=items,
                      source_ids=sorted(set(proofs)),target=facts['D']['text'],cents=int(cents),operand_order=self.operand_order,
                      graph_contract_id=contract_id(self.model['graph_key']),postfix=self.model['code'])
                if package:out[result][1]["price_unit"]=facts["E"]
                if actors.get("Sbuyer",{}).get("buyer_type"):
                    actor=actors["Sbuyer"]
                    out[result][1]["buyer_type"]=dict(actor["buyer_type"],subject=actor["text"],
                                                       start=actor["start"],end=actor["end"])
                return
            for fields,sids in choices[i]:
                mentions={k:v for k,v in fields.items() if k.startswith("S")}
                if any(k in actors and actors[k]["text"].casefold()!=v["text"].casefold()
                       for k,v in mentions.items()):continue
                current=actors|mentions
                base={k:v for k,v in fields.items() if k in ("P","T","C","D","E")}
                if set(base)&set(facts):continue
                extra=[(fields[f"Q{j}"],fields[f"I{j}"]) for j in range(2) if f"Q{j}" in fields]
                if len(lines)+len(extra)>2:continue
                combine(i+1,facts|base,lines+extra,proofs+sids,current)
        combine(0,{},[],[],{})
        return next(iter(out.values())) if len(assignments)==len(out)==1 else None

def snapshot_extensions(store):
    """Capture independently written, atomic evidence tables once per training run."""
    extension={}
    from moc_purchase_selectors import folder as selector_folder
    selectors=selector_folder(store)/"verified.json"
    if selectors.exists():extension["verified_price_terms"]=json.loads(selectors.read_bytes())
    from moc_purchase_operator_lessons import folder as operator_folder
    operator_file=operator_folder(store)/"qualified.json"
    if operator_file.exists():
        operators=[]
        for rec in json.loads(operator_file.read_bytes()):
            if rec.get("qualified") is True:
                operators.append({k:rec[k] for k in ("role","text","slots","anchors","qualified","evidence")})
        extension["operators"]=operators
    from moc_purchase_denominations import folder as denomination_folder
    verified=denomination_folder(store)/"verified.json"
    if verified.is_file():
        table=json.loads(verified.read_bytes())
        extension["denominations"]={k:v["scale"] for k,v in table.items()
                                     if v.get("scale") in (1,100) and len(set(v.get("evidence",[])))>=4}
    from moc_purchase_semantics import snapshot
    semantics=snapshot(store)
    if semantics:extension["semantics"]=semantics
    return extension

def compile_model(store,rows,graph_key=None,prior=None,*,extensions=None):
    qualified=[r for r in rows if r.get("qualified") is True]
    keys={json.dumps(r['graph_key'],sort_keys=True) for r in qualified if r.get('graph_key')}
    if graph_key:keys.add(json.dumps(graph_key,sort_keys=True))
    if prior:keys.add(json.dumps(prior['graph_key'],sort_keys=True))
    if not keys:
        keys={json.dumps(r["contract"],sort_keys=True) for r in store.records(include_evidence=False)
              if r.get("contract",{}).get("operation")=="solve_two_item_receipt"}
    if len(keys)!=1:return None,["Expected one qualified graph."]
    dependency=json.loads(next(iter(keys)))
    checked=_check_graph(store,dependency)
    if not checked:return None,["Stored receipt graph did not prove the required operator tree."]
    code,operand_order=checked
    record=store.lookup_execution(dependency)["program"]
    model=dict(graph_key=dependency,code=code.hex(),operand_order=list(operand_order),dependency=sha256(record[1].encode()).hexdigest(),
               relations=[],sentences=[],actors_exact=[],actors_nouns=[],fact_chart=True,local_fact_scope=True)
    model.update(snapshot_extensions(store) if extensions is None else extensions)
    if "denominations" in model:model["denominations"]=dict(model["denominations"])
    if prior:
        if prior["dependency"]!=model["dependency"]:return None,["The original numeric graph changed."]
        model["relations"]=list(prior["relations"]);model["sentences"]=list(prior["sentences"])
        for name in ("actors_exact","actors_nouns","container_links"):
            if name in prior:model[name]=list(prior[name])
        for name in ("denominations","item_inflections"):
            if name in prior:model[name]=dict(prior[name]) | model.get(name,{})
    known={sid for sid,*_ in model["sentences"]};errors=[]
    for r in qualified:
        if r["source_id"] in known:continue
        try:
            learned={}
            sentences,rel=_source_templates(r,learned)
            v=[Fraction(r["ports"][name]["value"]) for name in operand_order]
            if run(code,v)*100!=r["cents"]:raise ValueError("Source total does not match the admitted numeric graph.")
            for name in ("denominations","item_inflections"):
                current=model.get(name,{})
                if any(k in current and v!=current[k] for k,v in learned.get(name,{}).items()):
                    raise ValueError("Conflicting signed item or currency meanings.")
            for name in ("denominations","item_inflections"):
                if learned.get(name):model.setdefault(name,{}).update(learned[name])
            for link in learned.get("container_links",[]):
                table=model.setdefault("container_links",[])
                if link not in table:table.append(link)
            model["sentences"] += [[r["source_id"],q,seq] for q,seq in sentences]
            for actor in r.get("actors",[]):
                if actor.get("kind") not in ("buyer","seller") or len(set(actor.get("witnesses",[])))<2:continue
                raw=actor["text"];xs=normalized(tokens(raw))
                if 2<=len(xs)<=3 and xs[0] in ("a","an","the"):
                    title=" ".join(xs[1:])
                    if title not in model["actors_nouns"]:model["actors_nouns"].append(title)
                elif 1<=len(xs)<=3 and raw not in model["actors_exact"]:
                    # A verified group, possessive or multipart name is one
                    # actor. Preserve every token instead of opening a slot
                    # for a subject the reader would be unable to recognize.
                    model["actors_exact"].append(raw)
            known.add(r['source_id'])
            for item in rel:
                if item not in model["relations"]:model["relations"].append(item)
        except (ValueError,KeyError,TypeError) as exc:errors.append([r.get('source_id'),str(exc)])
    if model.get("denominations") or model.get("item_inflections") or model.get("container_links"):
        model["qualified_subclauses"]=True
    return model,errors

@lru_cache(maxsize=4)
def decode(payload):
    if not isinstance(payload,str) or not payload.isascii() or len(payload)>2250000:raise ValueError("Invalid purchase-role envelope")
    dec=zlib.decompressobj();raw=dec.decompress(b85decode(payload),1800000)
    if not dec.eof or dec.unused_data or dec.unconsumed_tail:raise ValueError("Invalid purchase-role record")
    m=json.loads(raw)
    if not (isinstance(m,dict) and isinstance(m.get('graph_key'),dict) and isinstance(m.get('dependency'),str)
            and re.fullmatch(r'[0-9a-f]{64}',m['dependency']) and isinstance(m.get('code'),str)
            and len(m['code'])==14 and isinstance(m.get('operand_order'),list) and sorted(m['operand_order'])==sorted(PHYSICAL)
            and isinstance(m.get('sentences'),list) and len(m['sentences'])<=15000 and isinstance(m.get('relations'),list)):
        raise ValueError("Invalid purchase-role fields")
    for row in m['sentences']:
        if not (isinstance(row,list) and len(row)==3 and isinstance(row[0],str) and type(row[1]) is bool
                and isinstance(row[2],list) and 0<len(row[2])<=170 and all(isinstance(x,str) for x in row[2])):
            raise ValueError("Invalid purchase-role construction")
        markers=[x for x in row[2] if x.startswith("@")]
        quantity_ids={x[-1] for x in markers if re.fullmatch(r"@Q[01]",x)}
        item_ids={x[2] for x in markers if re.fullmatch(r"@I[01][CD]?",x)}
        distinct=[x for x in markers if not x.startswith("@S")]
        if (not markers or len(distinct)!=len(set(distinct)) or quantity_ids!=item_ids or
                any(not re.fullmatch(r"@(?:[TCDPE]|Q[01]|I[01][CD]?|Sbuyer|Sseller)",x) for x in markers)):
            raise ValueError("Unclosed purchase-role construction")
    for n,indices,keepers in m["relations"]:
        if (type(n) is not int or not 1<=n<=5 or not isinstance(indices,list) or
            not all(type(i) is int and 0<=i<n for i in indices) or not isinstance(keepers,dict) or
            not all(isinstance(k,str) and k.isdigit() and 0<=int(k)<n and isinstance(v,str) for k,v in keepers.items())):
            raise ValueError("Invalid named-item relationship")
    for table in ('actors_exact','actors_nouns'):
        if not isinstance(m.get(table,[]),list) or not all(isinstance(x,str) for x in m.get(table,[])):
            raise ValueError("Invalid actor evidence")
    def strings(value):return isinstance(value,list) and all(isinstance(x,str) for x in value)
    if not isinstance(m.get('operators',[]),list):raise ValueError("Invalid operator set")
    for op in m.get("operators",[]):
        if (not isinstance(op,dict) or op.get('role') not in ('unit','goal','total') or not isinstance(op.get('text'),str)
            or not isinstance(op.get('slots'),dict) or not all(isinstance(v,str) for v in op['slots'].values())
            or not strings(op.get('anchors')) or not strings(op.get('evidence'))):
            raise ValueError("Invalid operator evidence")
    terms=m.get('verified_price_terms',{})
    if not isinstance(terms,dict):raise ValueError("Invalid price terms")
    for family,termspec in (('properties',('term',)),('selectors',('individual','collective'))):
        rows=terms.get(family,[])
        if (not isinstance(rows,list) or not all(isinstance(r,dict) and all(isinstance(r.get(k),str) for k in termspec)
                                                and strings(r.get('evidence')) for r in rows)):
            raise ValueError("Invalid signed price-term evidence")
    inflections=m.get("item_inflections",{})
    denominations=m.get("denominations",{})
    compounds=m.get("container_links",[])
    if (not isinstance(inflections,dict) or not all(k.isalpha() and isinstance(v,str) and v.isalpha() for k,v in inflections.items())
        or not isinstance(denominations,dict) or not all(k.isalpha() and type(v) is int and v in (1,100) for k,v in denominations.items())
        or not isinstance(compounds,list) or not all(strings(seq) and 1<=len(seq)<=2 for seq in compounds)):
        raise ValueError("Malformed receipt units or nominal references.")
    return Reader(m)

def _latest(store):
    i=0;last=None
    while True:
        row=store.lookup_execution(key(i)) or {}
        if not isinstance(row,dict):raise ValueError("Invalid purchase-role generation")
        p=row.get("program") or []
        if not p:return last
        if len(p)!=2 or p[0]!=VERSION:raise ValueError("Invalid purchase-role generation")
        last=(i,p[1]);i+=1

def lookup(store,prompt):
    if not isinstance(prompt,str) or len(prompt)>1000:return None
    if (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_purchase import lib as _pur_lib, take_json
        out = _C.c_void_p()
        rc = _pur_lib().anpm_purchase_roles_lookup(
            str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out)
        )
        if rc == 1:
            d = take_json(out)
            return int(d["cents"]), d["binding"]
        if rc == 0:
            return None
    try:
        active=_latest(store)
        if not active:return None
        i,payload=active;reader=decode(payload)
        dependency=reader.model["graph_key"];numerical=_check_graph(store,dependency)
        if not numerical or numerical!=(reader.code,tuple(reader.operand_order)):return None
        rec=store.lookup_execution(dependency) or {}
        program=rec.get("program") or []
        if len(program)!=2 or sha256(program[1].encode()).hexdigest()!=reader.model["dependency"]:return None
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,zlib.error,binascii.Error):
        # An incomplete checkpoint or invalid role table has no serving
        # authority. Return to the ordinary teacher-fallback path.
        return None
    out=reader.read(prompt)
    if out:out[1].update(generation=i,rule_id=contract_id(key(i)))
    return out


def _apply(prompt,changes):
    for a,b,text in sorted(changes,reverse=True):
        prompt=prompt[:a]+text+prompt[b:]
    return prompt

def _numeric_interventions(row):
    # Values define two alternative purchase receipts. Permuting the price
    # owners or switching a total and a quantity does not satisfy both.
    for k,u,p,target in ((2,5,7,11),(4,3,9,5)):
        by_name=dict(known_quantity=k,unknown_quantity=u,known_unit_price=p,total=k*p+u*target)
        delta=[]
        for n,num in by_name.items():
            span=row['ports'][n];a,b=_span(row['prompt'],span)
            delta.append((a,b,units.intervene_amount(span,num)))
        yield _apply(row['prompt'],delta),target*100,by_name

def _validate(reader,rows,controls):
    errors=[];checks=0;source_hits=0
    for row in rows:
        if not row.get('qualified'):continue
        q=row['prompt'];res=reader.read(q);checks+=1
        if not res or res[0]!=row['cents']:
            errors.append((row['source_id'],"Source did not bind with the verified price."));continue
        found=res[1]['ports']
        if any(Fraction(found[k]['value'])!=Fraction(row['ports'][k]['value']) or
               not (found[k]['start']<=row['ports'][k]['start']<=row['ports'][k]['end']<=found[k]['end'])
               for k in PORTS):
            errors.append((row['source_id'],"Input spans disagree."));continue
        if any(_span(q,actual)!=_span(q,row["items"][owner][role])
               for owner,item in res[1]["items"].items() for role,actual in item.items()):
            errors.append((row["source_id"],"Named item ownership or goal span disagrees."));continue
        package=next((ref["container"] for ref in row.get("referents",()) if ref.get("relation")=="container_content"),None)
        if package and ("price_unit" not in res[1] or _span(q,package)!=_span(q,res[1]["price_unit"])):
            errors.append((row["source_id"],"The unit of the priced item disagrees."));continue
        source_hits+=1
        for alt,targ,expected in _numeric_interventions(row):
            checks+=1;out=reader.read(alt)
            if not out or out[0]!=targ or any(Fraction(out[1]['ports'][n]['value'])!=val for n,val in expected.items()):
                errors.append((row['source_id'],"Failed changed numerical roles."))
        known=row['items']['known']['unit_price']['text']
        goal=row['items']['unknown']['goal']
        for bad in (_apply(q,[(goal['start'],goal['end'],known)]),
                    q+" The total also includes an undisclosed surcharge.",
                    q+" Instead find the combined price of both lines."):
            checks+=1
            if reader.read(bad):errors.append((row['source_id'],"Accepted changed goal or additional charge."))
    for control in controls:
        prompt=control if isinstance(control,str) else control['prompt']
        checks+=1
        if reader.read(prompt):errors.append((sha256(prompt.encode()).hexdigest(),"Boundary incorrectly executed."))
    return source_hits,checks,errors

def publish(store,rows,controls,*,graph_key=None):
    from moc_router_cycle import _lock,_save
    rows=list(rows);controls=[v if isinstance(v,str) else v["prompt"] for v in controls]
    if not any(r.get("qualified") is True for r in rows):return dict(decision="withheld",reason="No qualifying source.")
    folder=store.path/"purchase-role-evidence";folder.mkdir(exist_ok=True,parents=True)
    with _lock(folder/"role-publication.lock"):
        active=_latest(store)
        old={"rows":[],"controls":[]}
        if active:
            path=folder/("qualification-%d.json"%active[0])
            if not path.is_file():return dict(decision="withheld",reason="Prior validation evidence is unavailable.")
            old=json.loads(path.read_bytes())
            supplement=path.with_suffix(".controls.json")
            if supplement.is_file():
                extra=json.loads(supplement.read_bytes())
                old["controls"]=sorted(set(old["controls"])|set(extra))
        merged={r["source_id"]:r for r in old["rows"]}
        for r in rows:
            if r.get("qualified") is not True:continue
            # A later review may add signed actor interventions. A stale
            # partial lesson cannot silently strip them from the next release.
            prior=merged.get(r["source_id"])
            if prior and prior.get("actors") and not r.get("actors"):continue
            merged[r["source_id"]]=r
        rows=[merged[k] for k in sorted(merged)]
        controls=sorted(set(controls)|set(old["controls"]))
        extensions=snapshot_extensions(store)
        from moc_purchase_types import acquire
        signed=extensions.get("semantics") or {}
        if signed.get("slot_evidence"):
            extensions["nominal_total_scope"]=True
            types=acquire(store,rows,signed)
            if not types and active:
                types=decode(active[1]).model.get("buyer_types")
            if types:extensions["buyer_types"]=types
        rows,selection=select(store,rows,controls,graph_key=graph_key,incumbent=old["rows"],extensions=extensions)
        if not rows:return dict(decision="withheld",errors=selection["withheld"])
        model,invalid=compile_model(store,rows,graph_key,extensions=extensions)
        if invalid or not model:return dict(decision="withheld",errors=invalid)
        if active and model==decode(active[1]).model:
            # Selection retested every retained source and control. Keep
            # extra negative evidence on disk without duplicating the image.
            if controls!=old["controls"]:
                _save(supplement, controls)
            return dict(decision="verified",generation=active[0],withheld=selection["withheld"])
        reader=Reader(model)
        hits,checks,errors=_validate(reader,rows,controls)
        if errors or hits<1:return dict(decision="withheld",errors=errors,checks=checks,hits=hits)
        raw=zlib.compress(json.dumps(model,separators=(",",":"),sort_keys=True).encode(),9)
        gen=0 if not active else active[0]+1
        # Evidence is durable before the immutable serving generation is
        # admitted. Every subsequent expansion rechecks old source and scope.
        _save(folder/("qualification-%d.json"%gen),dict(rows=rows,controls=controls,checks=checks))
        store.admit(key(gen),[VERSION,b85encode(raw).decode()],dict(teacher_request_id=rows[0]["teacher_id"],
            source_count=len(rows),proof="Named-quantity agreement, complete source coverage, separate charted price/goal and changed-value tests.",
            graph_contract_id=contract_id(model['graph_key']),qualification_checks=checks))
    return dict(decision="admitted",generation=gen,raw_bytes=len(raw),source_hits=hits,checks=checks,
                graph_contract_id=contract_id(model['graph_key']),rule_id=contract_id(key(gen)),
                word_patterns=len(model['sentences']),withheld=selection["withheld"])

def select(store,rows,controls,*,graph_key=None,incumbent=(),extensions=None):
    """Separate an unrepresentable lesson from verified, compatible role lessons."""
    rows=list(rows);controls=list(controls);errors={};base={r["source_id"]:r for r in incumbent};new=[]
    if extensions is None:extensions=snapshot_extensions(store)
    if graph_key is None:
        graph_key=next((r.get("graph_key") for r in [*base.values(),*rows] if r.get("graph_key")),None)
    for r in sorted(rows,key=lambda r:r["source_id"]):
        if r.get("qualified") is not True:continue
        if r["source_id"] in base and r==base[r['source_id']]:continue
        m,err=compile_model(store,[r],graph_key,extensions=extensions)
        if not err:
            reader = Reader(m)
            _, _, err = _validate(reader, [r], controls)
            if err and base and reader.read(r["prompt"]) is None:
                # An independently grounded row can depend on a grammatical
                # relation already admitted by another purchase. Retry with
                # the immutable incumbent only. Every old source and negative
                # control is checked again before publishing the merged model.
                context = base | {r["source_id"]: r}
                combined, err = compile_model(store, list(context.values()), graph_key, extensions=extensions)
                if not err:
                    _, _, err = _validate(Reader(combined), [r], controls)
        if err:errors[r['source_id']]=err
        else:new.append(r)
    trial=base|{r['source_id']:r for r in new}
    def verify(values):
        data=list(values);model,err=compile_model(store,data,graph_key,extensions=extensions)
        if err or not data:return 0,0,err
        return _validate(Reader(model),data,controls)
    hits,checks,err=verify(trial.values())
    if err:
        # Individually valid constructions may interact. The incumbent stays
        # in every trial, so later wording cannot displace its correct routes.
        for r in new:
            candidate=base|{r['source_id']:r}
            hits,checks,failed=verify(candidate.values())
            if failed:errors[r['source_id']]=failed
            else:base=candidate
        hits,checks,err=verify(base.values());trial=base
    if err:raise ValueError("Incumbent purchase-role reader failed validation.")
    return list(trial.values()),dict(received=len(rows),retained=len(trial),checks=checks,source_hits=hits,
           accepted=sorted(trial),withheld=errors)
