"""Contrastive lexical classifier for the four independent counting preconditions."""
from collections import Counter, defaultdict
from itertools import permutations
from math import log, sqrt
import re

from moc_choice_role_forms import number_spans
from moc_count_scope import GUARDS, NOUNS, ROLES, _literal, parts, words
from moc_repeated_choices import Dimensions

# Fixed before independent scoring. A novel clause needs support at the whole-clause
# level as well as positive evidence for each independent mathematical assertion.
SETTINGS={"unit":.42,"guard":.48,"guard_margin":.09,"negative":.56,
          "role":.34,"role_margin":.075,"unknown_fraction":.23}


def literals(text):
    return [x.text for x in words(text) if x.text not in (".",",","?",";","and","!")]


def _feature(words):
    f=Counter({"w "+w:1 for w in words})
    f.update({"p "+x+" "+y:1.4 for x,y in zip(words,words[1:])})
    # A character feature supports inflection without a manually added word list.
    for w in set(words):
        if len(w)>=5 and w.isalpha():
            for i in range(len(w)-2): f["c "+w[i:i+3]]=.40
    return f


def _canon(tokens, inventory):
    result=[]
    for w in tokens:
        matches=[k for k in NOUNS if w in inventory.get(k,())]
        result.append("$" if w.startswith("#") else "@"+matches[0] if len(matches)==1 else w)
    return result


def _role_context(tokens,start,end,inventory):
    left=[w.text for w in tokens if w.end<=start][-4:]
    right=[w.text for w in tokens if w.start>=end][:4]
    left=left[::-1]; out={}
    for side,seq in (("l",left),("r",right)):
        for i,(lit,cm) in enumerate(zip(seq,_canon(seq,inventory))):
            out[f"{side}{i} {lit}"]=1/(i+1)
            out[f"{side}{i} {cm}"]=1/(i+1)
            if i==1: out[side+" "+seq[0]+" "+lit]=.9
        for i,w in enumerate(_canon(seq[:4],inventory)):
            if w=="$" or w in (".",",",";","?","!"):break
            if w in ("@choices","@slots"):
                out[f"{side} head {w}"]=1.8/(1+.3*i); break
    return out


def _named_list(row):
    a=row["annotation"]; span=_literal(row["prompt"],a["choices_span"])
    if not span: return None
    from moc_count_scope import _list
    if _list(row["prompt"],a) is None: return None
    return span[0],span[1],a["choices"]


def _noun_features(tokens, i):
    votes={}
    for label,offset in (("l",-1),("r",1)):
        words=[]
        for j in (1,2,3):
            k=i+j*offset
            if k<0 or k>=len(tokens): break
            w=tokens[k].text
            if w in (",",";","?",".","!"):break
            words.append("$" if w.startswith("#") else w)
            votes[label+str(j)+" "+words[-1]]=1/j
            if j>1: votes[label+str(j)+" "+" ".join(words)]=1.2/j
    return votes


def build(rows, hints=(), role_records=()):
    names=defaultdict(set)
    for r in rows:
        if r["qualified"]:
            for role in NOUNS:
                w=literals(r.get("names",{}).get(role+"_noun",""))
                if len(w)==1 and w[0] in literals(r["prompt"]): names[role].add(w[0])
    pos=defaultdict(set); neg=defaultdict(set); unit_pos=set();unit_neg=set()
    contexts={k:{} for k in NOUNS}
    for r in rows:
        if not r["qualified"]: continue
        ts=words(r["prompt"])
        for role in NOUNS:
            noun=literals(r.get("names",{}).get(role+"_noun",""))
            if len(noun)!=1: continue
            for i,t in enumerate(ts):
                if t.text==noun[0]:
                    c=_noun_features(ts,i);contexts[role][tuple(sorted(c.items()))]=1
    cue={r:{} for r in (*ROLES,"other")}; totals=set(); fixed=[]
    for r in rows:
        text=r["prompt"]; toks=words(text);a=r["annotation"]
        clauses=[tuple(_canon([w.text for w in seg],names)) for seg,_ in parts(toks)]
        if r["qualified"]:
            unit_pos.update(clauses)
            spans=r.get("spans",{})
            options=number_spans(text)
            enum=_named_list(r) if not spans.get("choices") else None
            if enum:
                options += [{"start":enum[0],"end":enum[1],"value":enum[2]}]
            for opt in options:
                sig=(opt["start"],opt["end"])
                label=next((role for role in ROLES if spans.get(role) and sig==(spans[role]["start"],spans[role]["end"])),None)
                if enum and sig==tuple(enum[:2]): label="choices"
                label=label or "other"
                feats=_role_context(toks,*sig,names)
                key=tuple(sorted(feats.items()))
                cue[label][key]=1
            for role,dep in r.get("dependencies",{}).items():
                patt=_canon(literals(dep["quote"]),names)
                if patt: fixed.append([patt,role,dep["value"]])
        else:
            unit_neg.update(clauses)
        for key in GUARDS:
            quote=a[key+"_evidence"]
            if _literal(text,quote):
                normalized=tuple(_canon(literals(quote),names))
                if normalized and r["qualified"] and a[key]:
                    pos[key].add(normalized)
                elif normalized and not a[key]:
                    neg[key].add(normalized)
        totals.update(w for cl in clauses for w in cl)
    for r in role_records:
        positions=r.get("source_roles") or {}
        if set(positions)!=set(ROLES): continue
        source=r["prompt"]; ts=words(source)
        for k,x in positions.items():
            if source[x["start"]:x["end"]]!=x["text"]:continue
            if x.get("kind")=="enumeration": continue
            features=_role_context(ts,x["start"],x["end"],names)
            cue[k][tuple(sorted(features.items()))]=1
    for h in hints:
        if h["guard"]=="unrestricted":
            negative=tuple(_canon(literals(h["negative"]),names));positive=tuple(_canon(literals(h["positive"]),names))
            if len(negative)>=2 and len(positive)>=2:
                unit_neg.add(negative); unit_pos.add(positive); totals.update(positive); totals.update(negative)
        if h["guard"] in GUARDS:
            for group,field in ((pos,"positive"),(neg,"negative")):
                pat=tuple(_canon(literals(h[field]),names))
                if len(pat)>=2:
                    group[h["guard"]].add(pat)
                    totals.update(pat)
    return {"names":{k:sorted(v) for k,v in names.items()},
            "pos":{k:sorted(v) for k,v in pos.items()},"neg":{k:sorted(v) for k,v in neg.items()},
            "pos_units":sorted(unit_pos),"neg_units":sorted(unit_neg-unit_pos),
            "roles":{k:[dict(v) for v in group] for k,group in cue.items()},
            "noun_contexts":{k:[dict(v) for v in group] for k,group in contexts.items()},
            "vocabulary":sorted(totals),"fixed":fixed}


def _norm(f):
    length=sqrt(sum(v*v for v in f.values())) or 1
    return {k:v/length for k,v in f.items()}


def _dot(a,b):
    return sum(v*b.get(k,0) for k,v in a.items())


class LexicalScope:
    def __init__(self,data):
        self.settings=data.get("settings",SETTINGS)
        self.names={k:set(v) for k,v in data["names"].items()}
        p,n=data["pos_units"],data["neg_units"]
        samples=[*p,*n,*[x for tab in (data["pos"],data["neg"]) for records in tab.values() for x in records]]
        df=Counter(f for row in samples for f in _feature(row))
        self.idf={k:1+log((len(samples)+1)/(num+1)) for k,num in df.items()}
        self.pos=[self.vector(c) for c in p];self.neg=[self.vector(c) for c in n]
        self.guards={g:([self.vector(c) for c in data["pos"].get(g,())],
                        [self.vector(c) for c in data["neg"].get(g,())]) for g in GUARDS}
        self.roles={r:[_norm(v) for v in data["roles"].get(r,())] for r in (*ROLES,"other")}
        self.known=set(data["vocabulary"]);self.fixed=data["fixed"]
        self.noun_contexts={r:[_norm(f) for f in group] for r,group in data["noun_contexts"].items()}

    def inventory(self,ts):
        learned={r:set(v) for r,v in self.names.items()}
        occurrences=defaultdict(list)
        for i,t in enumerate(ts):
            if t.text.isalpha() and t.text not in self.known and all(t.text not in ss for ss in learned.values()):
                occurrences[t.text].append(i)
        for word,locs in occurrences.items():
            contexts=[_norm(_noun_features(ts,i)) for i in locs]
            results=sorted(((sum(self.closest(q,vs) for q in contexts)/len(contexts),r)
                            for r,vs in self.noun_contexts.items()),reverse=True)
            if len(results)>=2 and results[0][0]>=.53 and results[0][0]-results[1][0]>.14:
                learned.setdefault(results[0][1],set()).add(word)
        return learned

    def vector(self,words):
        return _norm({k:v*self.idf.get(k,3) for k,v in _feature(words).items()})

    @staticmethod
    def closest(vec,group):
        return max((_dot(vec,w) for w in group),default=0)

    def _roles(self,source,tokens,inventory):
        ns=number_spans(source)
        if not (2<=len(ns)<=6):return None
        scores=[]
        for x in ns:
            f=_norm(_role_context(tokens,x["start"],x["end"],inventory))
            scores.append({k:self.closest(f,g) for k,g in self.roles.items()})
        assignments={}
        for i,j in permutations(range(len(ns)),2):
            a,b=ns[i],ns[j]; c,s=a["value"],b["value"]
            if not (2<=c<=32 and 1<=s<=16):continue
            if any(k not in (i,j) and ns[k]["value"]!=1 for k in range(len(ns))):continue
            sc=(scores[i]["choices"],scores[j]["slots"])
            if min(sc)<self.settings["role"]:continue
            margin=min(sc[0]-scores[i]["slots"],sc[1]-scores[j]["choices"])
            if margin<0:continue
            assignments[(c,s)]=max(assignments.get((c,s),(-1,None,None)),
                                     (sum(sc)+margin,i,j))
        ordered=sorted(((s,p) for p,s in assignments.items()),reverse=True)
        if not ordered or len(ordered)>1 and ordered[0][0][0]-ordered[1][0][0]<self.settings["role_margin"]:
            return None
        (_,i,j),(c,s)=ordered[0]
        return Dimensions(c,s),{"choices":ns[i],"slots":ns[j]}

    def predict(self,text):
        token=words(text);segments=parts(token)
        if not 1<=len(segments)<=24 or sum(q for _,q in segments)!=1:return None
        inventory=self.inventory(token)
        roles=self._roles(text,token,inventory)
        if not roles:return None
        dims,bindings=roles
        canon=[_canon([w.text for w in frag],inventory) for frag,q in segments]
        flat=[w for c in canon for w in c]
        for pat,role,required in self.fixed:
            if any(flat[i:i+len(pat)]==pat for i in range(len(flat)-len(pat)+1)) and bindings[role]["value"]!=required:
                return None
        signals={g:[0.,0.] for g in GUARDS};support=[]
        for cl in canon:
            if not cl: return None
            unfamiliar=sum(x not in self.known for x in cl)
            if unfamiliar/len(cl)>self.settings["unknown_fraction"]:return None
            core=self.vector(cl)
            sp=self.closest(core,self.pos);sn=self.closest(core,self.neg)
            if sp<self.settings["unit"] or (sn>=self.settings["negative"] and sn>=sp-.025):return None
            support.append(round(sp,3))
            # Short windows let two different facts live in one sentence without
            # letting a later exception disappear from whole-clause screening.
            windows=[core]
            for size in (3,5,8):
                if size<len(cl):
                    windows.extend(self.vector(cl[i:i+size]) for i in range(len(cl)-size+1))
            for g,(pos,neg) in self.guards.items():
                for ix,family in enumerate((pos,neg)):
                    val=max((self.closest(w,family) for w in windows),default=0)
                    signals[g][ix]=max(signals[g][ix],val)
        if any(p<self.settings["guard"] or p-n<self.settings["guard_margin"] for p,n in signals.values()):return None
        return dims,{"kind":"learned_count_scope_classifier","verified_guards":{g:{
                 "positive":round(pos,3),"opposing":round(neg,3)} for g,(pos,neg) in signals.items()},
                 "clause_support":support,**bindings}
