"""Compile signed receipt sentences into a chart of typed, composable facts."""
from collections import defaultdict
import re

# Closed-class conjunctions can mark boundaries; their presence alone never
# supplies a price basis, a total, a request, or a named quantity.
COORD={"and",",",";",":"}
ARTICLES={"a","an","the"}
COPULA={"is","are","was","were"}
DO={"do","does","did"}
# Nonassertive and restricting operators preserve scope. They are never
# optional grammatical glue and cannot terminate an independently usable fact.
BOUNDARY={"if","whether","or","unless","except","instead","but","without","not","never","only","per"}

def normalize(x):
    if x in {"a","an"}:return "~indefinite"
    if x in COPULA:return "~be"
    if x in DO:return "~do"
    return x

def facts(seq):
    tags={s for s in seq if s.startswith("@")}
    present=set()
    for i in range(2):
        q=f"@Q{i}" in tags
        names=[m for m in tags if m.startswith(f"@I{i}")]
        if q!=bool(names):return None
        if q:present.add("inventory"+str(i))
    named=("@C" in tags or any(x.startswith("@I") and x.endswith("C") for x in tags))
    if named!=("@P" in tags) or ("@E" in tags and not named):return None
    if named:present.add("unit")
    if "@T" in tags:present.add("total")
    if "@D" in tags or any(x.startswith("@I") and x.endswith("D") for x in tags):present.add("goal")
    return frozenset(present) if present else None

def localize(seq):
    order={}
    out=[]
    for t in seq:
        if t.startswith(("@Q","@I")):
            n=order.setdefault(t[2],len(order));t=t[:2]+str(n)+t[3:]
        out.append(normalize(t))
    return out

def fragments(model):
    output=[];strong=defaultdict(set)
    for sid,q,raw in model["sentences"]:
        whole=facts(raw)
        if whole and len(whole)==1:
            mode=next(iter(whole))
            for t in raw:
                if t.isalpha() and t not in ARTICLES|COPULA|DO|COORD:strong[mode].add(t)
    for sid,question,word in model["sentences"]:
        total=facts(word)
        if not total:continue
        n=len(word);cuts={0,n}
        # Cut only where *both* sides close their typed roles: a price and
        # its named owner (or a quantity and its item) must stay together.
        for i in range(1,n):
            left,right=facts(word[:i]),facts(word[i:])
            if not left or not right or left&right:continue
            if word[i-1]=="$" or word[i] in BOUNDARY or word[i-1] in BOUNDARY:continue
            cuts.add(i)
        for a in sorted(cuts):
            for b in sorted(cuts):
                if b<=a:continue
                seq=word[a:b];kinds=facts(seq)
                if not kinds:continue
                if any(t in BOUNDARY for t in seq):continue
                # An isolated scalar amount needs an observed whole-price
                # relation or a governing purchase connector on this side.
                # A prefix cannot inherit an unfinished 'per' or 'at' suffix.
                if kinds=={'total'} and (a!=0 or b!=n):
                    lexical={w for w in seq if w.isalpha()}
                    if not lexical&strong['total'] and not lexical.intersection({'for'}):continue
                if ('unit' in kinds or 'goal' in kinds) and (a!=0 or b!=n):
                    # The edge of a price predicate can carry its only unit
                    # marker. Cropping just before that word would turn a
                    # bundle into an individual quotation. Retain its full
                    # conjunct unless a native operator lesson licenses it.
                    conjunct=(a==0 or word[a-1] in COORD) and (b==n or word[b] in COORD)
                    if not conjunct:continue
                if seq[0] in COORD or seq[-1] in COORD:continue
                if seq[-1] in ('for','with','at','of','by','from','to','including'):continue
                output.append([sid,False,localize(seq)])
    # Native operator receipts cover an entire single fact and independently
    # tested signed contrasts. Insert exact literal slots into each phrase.
    from moc_purchase_roles import tokens
    for rec in model.get('operators',[]):
        if rec.get("qualified") is not True or not rec.get("evidence"):continue
        text=rec["text"];kind=rec["role"]
        mapping={'total':{'total':'@T'},'unit':{'owner':'@C','known_unit_price':'@P'},'goal':{'target':'@D'}}
        if kind not in mapping:continue
        spans=[]
        for k,marker in mapping[kind].items():
            val=rec.get("slots",{}).get(k)
            if isinstance(val,dict):val=val.get("text")
            if not val or text.casefold().count(val.casefold())!=1:break
            a=text.casefold().index(val.casefold());b=a+len(val)
            if val.startswith('$'):a+=1
            spans.append((a,b,marker))
        if len(spans)!=len(mapping[kind]):continue
        seq=[];last=0
        for a,b,m in sorted(spans):
            if a<last:break
            seq.extend(t[0] for t in tokens(text[last:a]));seq.append(m);last=b
        else:
            seq.extend(t[0] for t in tokens(text[last:]));seq=[w for w in seq if w not in '.?!;']
            if facts(seq):output.append([rec['evidence'][0],False,localize(seq)])
    return output


class Chart:
    def __init__(self,model):
        from moc_purchase_roles import Reader
        m=dict(model);m.pop('fact_chart',None);m.pop('semantics',None)
        rules=fragments(model)
        # Deduplicate before construction. A single native source suffices for
        # identical complete fragments; different terms keep their IDs.
        m['sentences']=list({(q,tuple(w)):(sid,q,w) for sid,q,w in rules}.values())
        self.partial=Reader(m)
        self.goals=Goal(rules)
        from moc_purchase_local_facts import LocalFacts
        self.local=LocalFacts(model) if model.get("local_fact_scope") else None
        self.punctuation=COORD
        self.price_conditions=self._conditions(model,rules)

    @staticmethod
    def _conditions(model,rules):
        # A prefix is meaningful only if its remaining predicate is also
        # independently certified as the unit price of a named item.
        if not model.get("qualified_subclauses"):return {}
        units={tuple(words):identity for identity,_,words in rules if facts(words)=={"unit"}}
        wrappers={}
        for identity,_,raw in model["sentences"]:
            if raw.count(",")!=1 or facts(raw)!={"unit","goal"}:continue
            stop=raw.index(",")
            if facts(raw[stop+1:])!={"goal"} or not raw[0].isalpha():continue
            shape=tuple(localize(raw[1:stop]))
            if shape in units and units[shape]!=identity:
                wrappers[raw[0]]=[identity,units[shape]]
        return wrappers

    def parse(self,ts,is_question,text):
        if ts and ts[0][0] in self.price_conditions:
            split=[i for i,t in enumerate(ts) if t[0]==","]
            if len(split)!=1:return []
            j=split[0]
            if j<2 or j>=len(ts)-1:return []
            left=self._parse(ts[1:j],False,text)
            right=self._parse(ts[j+1:],is_question,text)
            matches=[]
            for price,sources in left:
                if set(price)-{"E"}!={"P","C"}:continue
                for request,proofs in right:
                    if set(request)=={"D"}:
                        ids=sources+proofs+self.price_conditions[ts[0][0]]
                        matches.append((price|request,ids))
            return matches
        return self._parse(ts,is_question,text)

    def _parse(self,ts,is_question,text):
        norm=[(normalize(w),a,b) for w,a,b in ts];n=len(norm)
        reachable={0:[({},[],[],{})]};complete=[];dedup={}
        # Each state spans [0,i) fully. Retain at most two named inventory
        # lines and a single value, ownership, goal and total.
        for i in range(n):
            prev=reachable.get(i)
            if not prev:continue
            if any(len(st)>256 for st in reachable.values()):return []
            start=i
            if norm[i][0] in self.punctuation:
                if not i:continue
                start+=1
                if start>=n:continue
            candidates=self.partial.parse_sentence(norm[start:],False,text,prefix=True)
            goal_ends=[n]+[j for j in range(start+2,n) if norm[j][0] in COORD]
            for end in goal_ends:
                candidates.extend(self.goals.match(norm[start:end],text,self.partial))
                if self.local:candidates.extend(self.local.events(ts[start:end],text,self.partial))
            for end,fd,ids in candidates:
                if not end:continue
                bare={k:v for k,v in fd.items() if k in ("T","P","C","D","E")}
                pairs=[(fd[f"Q{j}"],fd[f"I{j}"]) for j in range(2) if f"Q{j}" in fd]
                subjects={k:v for k,v in fd.items() if k.startswith('S')}
                for fs,ls,ev,actors in prev:
                    if set(fs)&set(bare) or len(ls)+len(pairs)>2:continue
                    if any(k in actors and value["text"].casefold()!=actors[k]["text"].casefold() for k,value in subjects.items()):continue
                    nxt=(fs|bare,ls+pairs,ev+ids,actors|subjects)
                    pos=end+start
                    if pos==n:
                        if is_question and 'D' not in nxt[0]:continue
                        features=dict(nxt[0])|nxt[3]
                        for j,(q,name) in enumerate(nxt[1]):features.update({f'Q{j}':q,f'I{j}':name})
                        complete.append((features,nxt[2]))
                    else:
                        state=reachable.setdefault(pos,[])
                        signature=tuple(sorted((k,v['start']) for k,v in nxt[0].items()))+tuple(x[0]['start'] for x in nxt[1])+tuple(sorted((k,v['start']) for k,v in nxt[3].items()))
                        seen=dedup.setdefault(pos,set())
                        if signature not in seen:seen.add(signature);state.append(nxt)
        return complete

class Goal:
    """Induce the meaning-bearing skeleton of requests for an individual price."""
    def __init__(self,rules):
        self.keys={};self.morph={}
        forms={self.skeleton(s):ref for ref,_,s in rules if facts(s)=={'goal'}}
        # Optional single-unit descriptions come from intact, independently
        # signed goal pairs with and without the word right before the item.
        self.optional={}
        for shape,ref in forms.items():
            ix=shape.index("@D")
            if not ix:continue
            shorter=shape[:ix-1]+shape[ix:]
            if shorter in forms and forms[shorter]!=ref:
                self.optional[shape[ix-1]]=(ref,forms[shorter])
        for shape,ref in forms.items():
            self.keys.setdefault(self.reduce(shape),ref)

    @staticmethod
    def skeleton(seq):
        raw=[x for x in seq if x not in (".","?","!")]
        # These are syntactic inflections in a purchase question. Preserve
        # all relational and content words, especially tests on an item,
        # pronouns tying it to a payer, negation and alternative goals.
        out=[];i=0
        while i<len(raw):
            word=raw[i]
            if raw[i:i+2]==["how","much"]:out.append("~amount-question");i+=2;continue
            if word=="what":out.append("~what");i+=1;continue
            if word in ARTICLES|COPULA|DO|{"~article","~indefinite","~be","~do"}:
                i+=1;continue
            if word in ("can","could","would") and raw[i+1:i+2]==["you"]:
                out.append("~request");i+=2;continue
            out.append(word);i+=1
        # Nominal possession is an alternate construction for the same
        # property of the same individual; a changed property is retained.
        for i in range(len(out)-3):
            if out[i:i+3]==["@D","'","s"]:
                out[i:i+4]=[out[i+3],"of","@D"];break
        return tuple(out)

    def reduce(self,shape):
        ix=shape.index("@D")
        if ix and shape[ix-1] in self.optional:
            return shape[:ix-1]+shape[ix:]
        return shape

    def match(self,ts,text,partial):
        from moc_purchase_roles import _fragment,normalized,stem
        words=normalized(ts)
        for a in range(len(ts)):
            for b in range(a+1,min(len(ts),a+5)+1):
                atom=ts[a:b]
                if not partial.accept_item(atom):continue
                # Do not turn an aggregate question about a plural group into
                # an individual price by removing its determiner.
                if stem(atom[-1][0])!=atom[-1][0]:continue
                shape=self.skeleton([*words[:a],"@D",*words[b:]])
                key=self.reduce(shape)
                if key in self.keys:
                    refs=[self.keys[key]]
                    if key!=shape:refs.extend(self.optional[shape[shape.index("@D")-1]])
                    yield len(ts),{"D":_fragment(atom,text)},refs
