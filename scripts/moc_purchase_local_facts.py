"""Infer purchase fact denotations from named anchors and complete lexical scope."""
from collections import defaultdict
from fractions import Fraction
from moc_purchase_roles import _fragment,number_value,normalized,stem,tokens
from moc_purchase_fact_chart import facts,COORD,ARTICLES,COPULA,DO

# General closed-class grammar. Reuse and price-basis operators are kept in
# the semantic evidence. Conditionals and negative quantifiers always survive.
FUNCTION=ARTICLES|COPULA|DO|set("i me my we our us you your he she they their it its this that there can could would has have had of to at in on by with from as for".split())|COORD
LOGIC=set("whether if unless except without nor neither never not only maybe approximately assuming before after refund excluding less greater more fewer additional extra another qualifying solely".split())


def lemma(w):
    if w in COPULA:return "@be"
    if w in DO:return "@do"
    if w in ("a","an"):return "@indef"
    if w.endswith("ied") and len(w)>4:return w[:-3]+"y"
    if w.endswith("ed") and len(w)>4:return w[:-1] if w[-3] in "cgsv" else w[:-2]
    return stem(w)

def words(seq):
    return {lemma(x) for x in seq if x.isalpha()}

def complete(predicate):
    return {x for x in predicate if x in ("total","unit","goal") or x.startswith("inventory")}

class LocalFacts:
    def __init__(self,model):
        evidence=model.get("verified_price_terms") or {}
        self.selectors=[(tuple(lemma(w) for w in t["individual"].split()),t["evidence"]) for t in evidence.get("selectors",[]) if t.get("evidence")]
        self.collectives=[tuple(lemma(w) for w in t["collective"].split()) for t in evidence.get("selectors",[]) if t.get("evidence")]
        self.basis={w for term,_ in self.selectors for w in term}
        self.properties={lemma(t["term"]):t["evidence"] for t in evidence.get("properties",[]) if t.get("evidence")}
        self.allowed=defaultdict(set);self.terms=defaultdict(set);self.intents=set();self.joins=set()
        self.total_witnesses=[];self.proofs=defaultdict(dict);self.optional_actors=set(model.get('actors_exact',[]))
        self.operators=defaultdict(set)
        for r in model.get("operators",[]):
            if not r.get("qualified"):continue
            for a in r["anchors"]:
                shape=tuple(lemma(w) for w,_,_ in tokens(a))
                if shape:self.operators[r["role"]].add(shape)
            lex=words([w for w,_,_ in tokens(r["text"])])
            self.allowed[r["role"]].update(lex);self.terms[r["role"]].update(lex)
        for sid,question,seq in model["sentences"]:
            raw=facts(seq)
            if not raw:continue
            kinds=complete(raw);lex=words(seq)
            if kinds=={"goal"}:
                mode="goal";self.intents.add(lemma(seq[0]));self.goalsink(sid,lex)
            elif kinds=={"unit"}:mode="unit"
            elif not (kinds&{"goal","unit"}):
                mode="basket" if any(x.startswith("inventory") for x in kinds) else "total"
                if 'total' in kinds:
                    self.allowed['total'].update(lex)
                    if kinds=={'total'}:
                        self.terms['total'].update(lex)
                        substantive=lex-({lemma(w) for w in FUNCTION}|self.basis)
                        if len(substantive)>=2:self.total_witnesses.append((sid,substantive))
            else:continue
            self.allowed[mode].update(lex);self.terms[mode].update(lex)
            for w in lex:self.proofs[mode].setdefault(w,sid)
            if mode=='basket':
                qpos=[i for i,w in enumerate(seq) if w.startswith('@Q')];items=[i for i,w in enumerate(seq) if w.startswith('@I')]
                if len(qpos)==len(items)==2:
                    lo=max(qpos[0],items[0]);hi=min(qpos[1],items[1])
                    between=tuple(lemma(w) for w in seq[lo+1:hi] if not w.startswith('@') and w!='$')
                    if 0<len(between)<=5:self.joins.add(between)
        empty=({lemma(w) for w in FUNCTION}|self.basis)
        # Only a separate contrast of monetary values, quantities and
        # physical measurements can license a new semantic property word.
        self.price=set(self.properties)
        self.total=self.terms['total']-empty
        self.function={lemma(w) for w in FUNCTION}
        self.vocab=self.allowed['basket']|self.allowed['total']|self.function

    def goalsink(self,sid,lex):
        for w in lex:self.proofs['goal'].setdefault(w,sid)

    def goals(self,ts,text,partial):
        seq=normalized(ts);n=len(seq)
        if not 3<=n<=28 or lemma(seq[0]) not in self.intents or set(seq)&LOGIC:return
        for a in range(n):
            for b in range(a+1,min(n,a+5)+1):
                group=ts[a:b]
                if not partial.accept_item(group) or stem(seq[b-1])!=seq[b-1]:continue
                remainder=seq[:a]+seq[b:];lex=words(remainder)
                if any(not w.isalpha() and w not in ("'","-") for w in remainder):continue
                props=lex&self.price
                if not props or not lex.issubset(self.allowed['goal']|self.function):continue
                # Preserve the question's complete property. A second item,
                # a total/fee qualifier, a comparison, or a second task
                # cannot be discarded. An item request with no basis word
                # needs a learned singular price construction in the chart.
                prefix=tuple(lemma(w) for w in seq[:a])
                singular=next((ids for term,ids in self.selectors if len(term)<=len(prefix) and prefix[-len(term):]==term),None)
                if not singular:continue
                if (lex & (self.total-self.price-self.terms['goal'])) or set(remainder)&COORD:continue
                wrong=set(lex)-self.function-self.basis-props
                if any(w not in self.proofs['goal'] for w in wrong):continue
                proof=list(singular)+[rid for w in props for rid in self.properties[w]]+[self.proofs['goal'].get(w) for w in wrong]
                proof=[x for x in proof if x]
                if proof:yield n,{'D':_fragment(group,text)},proof

    def baskets(self,ts,text,partial):
        seq=normalized(ts);n=len(seq)
        if n>65 or set(seq)&(LOGIC|{"may","might","could","would","can","should","must","approximately","perhaps","roughly"}):return
        markers=[i for i,v in enumerate(seq[:-1]) if v=='$' and number_value(seq[i+1],False) is not None]
        if len(markers)!=1:return
        cash=markers[0];tspan=_fragment(ts[cash:cash+2],text);tspan['value']=number_value(seq[cash+1],False)
        if Fraction(tspan['value'])<=0:return
        options=[]
        for a in range(n):
            if a in (cash,cash+1):continue
            for b in range(a+1,min(n,a+3)+1):
                v=number_value(text[ts[a][1]:ts[b-1][2]],True)
                if v is None or v<=0:continue
                for e in range(b+1,min(n,b+5)+1):
                    if not partial.accept_item(ts[b:e]):continue
                    options.append((a,b,e,v))
        for i,(a,b,e,k) in enumerate(options):
            for f,g,h,u in options[i+1:]:
                if f<e:continue
                between=tuple(lemma(w) for w in seq[e:f] if w.isalpha() or w in COORD)
                if not between or between not in self.joins:continue
                taken=set(range(a,e))|set(range(f,h))|{cash,cash+1}
                left=[w for j,w in enumerate(seq) if j not in taken];lex=words(left)
                if any(not w.isalpha() and w not in COORD for w in left):continue
                if not lex.issubset(self.vocab):continue
                if any(w in left for w in ('each','apiece','per','both')):continue
                # A scalar in a basket can be an individual quote or an
                # ancillary payment. Require a grounded aggregate indicator
                # or a purchase relation with the same observed price link.
                signs=lex&self.total
                observed_link=(cash>h and seq[h:cash]==('for',) or cash+2<a and seq[cash+2:a]==('for',))
                relation=[sid for sid,terms in self.total_witnesses if terms.issubset(lex)]
                if not relation and not observed_link:continue
                ids=relation+[self.proofs['total'].get(s) or self.proofs['basket'].get(s) for s in signs]
                ids+=[self.proofs['basket'].get(s) for s in lex if s not in self.function]
                ids=[x for x in ids if x]
                if not ids:continue
                yield n,dict(Q0=dict(_fragment(ts[a:b],text),value=k),I0=_fragment(ts[b:e],text),
                             Q1=dict(_fragment(ts[f:g],text),value=u),I1=_fragment(ts[g:h],text),T=tspan),ids

    def events(self,ts,text,partial):
        yield from self.baskets(ts,text,partial)
        yield from self.goals(ts,text,partial)
