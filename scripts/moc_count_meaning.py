"""Compose locally witnessed counting predicates and type-check their numeric arguments."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import re
from pathlib import Path
import zlib

from moc_choice_role_forms import number_spans
from moc_count_scope import GUARDS, ROLES, _literal, _list
from moc_repeated_choices import Dimensions

VERSION = 'bounded-count-predicates.v1'
# General English function classes. Domain-bearing predicates and risky modifiers
# are acquired from teacher evidence. Removing an article cannot remove negation.
ARTICLES = {'a','an','the'}
PREP = {'at','in','on','of','with','by','to','for','from','into','across','over','as'}
MODALS = {'can','could','may','might','must','would','shall','should','will'}
BE = {'is','are','was','were','being','been','be'}
PRONOUN = {'i','we','you','he','she','they','it','them','me','us','my','our','their','its','his','her','your'}
BOUNDARY = set(',.?!;:')
GENERIC = ARTICLES | PREP | MODALS | PRONOUN | BE | {'and','or','a','has','have','do','does','how','many','there','that','this','these','those'}
TOKEN = re.compile(r"[A-Za-z]+|[0-9]+|[^\w\s]",re.ASCII)
# Negations and scope operators are grammatical properties with broad use in
# every domain. Such an operator must be covered by a full certified reading.
POLARITY = {'not','no','nor','neither','never','without','cannot','whether','if','unless','except','but','only','instead','otherwise','until','provided','despite'}

@lru_cache(maxsize=8192)
def stem(raw):
    w=raw.lower()
    if w in BE: return 'be'
    if w in ('has','had'): return 'have'
    if w in ('does','did'): return 'do'
    if w in ('chosen','chose'): return 'choose'
    if w.endswith('ies') and len(w)>4: return w[:-3]+'y'
    if len(w)>=5 and w.endswith(('sses','ches','shes','xes')):return w[:-2]
    if len(w)>=4 and w.endswith('s') and not w.endswith(('ss','us','is')) and w not in ('this','thus'):w=w[:-1]
    if len(w)>5 and w.endswith('ing'):
        w=w[:-3]
        if len(w)>2 and w[-1]==w[-2]: w=w[:-1]
    elif len(w)>4 and w.endswith('ed'):
        w=w[:-2]
        if len(w)>2 and w[-1]==w[-2]: w=w[:-1]
    return w

def tokenize(text):
    nums={x['start']:x for x in number_spans(text)}
    tokens=[];last=-1
    for m in TOKEN.finditer(text):
        if m.start()<last:continue
        n=nums.get(m.start())
        if n:tokens.append(('#'+str(n['value']),m.start(),n['end']));last=n['end']
        else:tokens.append((stem(m[0]),m.start(),m.end()))
    return tokens

def spans(seq):
    """Conjunctions separate supported assertions but all operands remain in scope."""
    parts=[];cur=[]
    for w,a,b in seq:
        if w in BOUNDARY or w=='and':
            if cur:parts.append(cur);cur=[]
        elif w=='-':continue
        else:cur.append((w,a,b))
    if cur:parts.append(cur)
    return parts

def contained(source,pattern):
    n=len(pattern)
    return any(tuple(source[i:i+n])==tuple(pattern) for i in range(len(source)-n+1)) if n else False

def fragments(words,n=4):
    return {tuple(words[i:i+k]) for k in range(1,min(n,len(words))+1) for i in range(len(words)-k+1)}

def noun_normal(w,names):
    matches=[k for k,ss in names.items() if w in ss]
    return '@'+matches[0] if len(matches)==1 else w

def normalize(seq,names):
    return [noun_normal(w,names) if not w.startswith('#') else '#' for w in seq if w not in ARTICLES]

def tokens_only(text):
    return [w for w,_,_ in tokenize(text) if w not in BOUNDARY and w not in ('and','-')]

@lru_cache(maxsize=1)
def concrete_words():
    import json
    contents=json.loads(zlib.decompress((Path(__file__).resolve().parent/'data/count-entity-nouns-v1.zlib').read_bytes()))
    return {k:frozenset(stem(w) for w in ws) for k,ws in contents.items()}

# This is grammatical scope: a universal quantifier binds the role to which the
# local assignment applies. It can never on its own prove an assignment exists.
UNIVERSAL={'every','each','all'}
def unanimous_atoms(positive):
    owners=defaultdict(set)
    for p,uid in positive:
        for gram in fragments(p,3):owners[gram].add(uid)
    return [(p,tuple(sorted(ids))) for p,ids in owners.items() if len(ids)>=2 and
            any(w.isalpha() and w not in GENERIC|UNIVERSAL|POLARITY for w in p)]

def grammatical(seq):
    """A local, affirmative predicate shape with argument types retained."""
    out=[]
    for w in seq:
        if w in ARTICLES or w in ('of','be'):continue
        if w in UNIVERSAL:w='∀'
        elif w in ('can','may','could'):w='◇'
        elif w in PRONOUN:w='pron'
        out.append(w)
    return tuple(out)


def build(rows,hints,lexicon,role_history=()):
    """Learn sub-clause witnesses and the argument/goal vocabulary from signed examples."""
    good=[r for r in rows if r.get('qualified') and r.get('label_id')]
    names=defaultdict(set)
    for row in good:
        for k in ('slots','choices','outcomes'):
            noun=tokens_only(row.get('names',{}).get(k+'_noun',''))
            if len(noun)==1 and noun[0] in tokens_only(row['prompt']):names[k].add(noun[0])
    head_mod=defaultdict(set)
    pos=defaultdict(dict);segok={};neg=defaultdict(set);legal=set();support=defaultdict(set);query=set(); issue=set()
    def anchor(g,text,source):
        p=tuple(normalize(tokens_only(text),names))
        if not p or not set(p)-{'#',*GENERIC}:return
        pos[g].setdefault(p,set()).add(source)
    for row in rows:
        source=row['label_id'];q=row['prompt']; a=row['annotation']; positive=row['qualified']
        if positive:legal.update(tokens_only(q))
        for guard in GUARDS:
            quote=a.get(guard+'_evidence','')
            if not quote or _literal(q,quote) is None:continue
            if positive:anchor(guard,quote,source)
            elif not a[guard]:neg[guard].add(tuple(normalize(tokens_only(quote),names)))
        if not positive:continue
        for group in spans(tokenize(q)):
            norm=tuple(normalize([x[0] for x in group],names));segok[norm]=source
            if a.get('total_count_evidence') and _literal(q,a['total_count_evidence']):
                s,e=_literal(q,a['total_count_evidence'])
                if group[0][1]<=s and group[-1][2]>=min(e,len(q.rstrip('?!'))):
                    query.add(norm)
            for k in ROLES:
                span=(row.get('spans') or {}).get(k)
                if not span or not group[0][1]<=span['start']<=group[-1][2]:continue
                index=next((i for i,x in enumerate(group) if x[1]==span['start']),None)
                if index is None:continue
                before=[w for w,_,_ in group[:index]]
                after=[w for w,_,_ in group[index+1:]]
                for j in range(min(4,len(after))):
                    if after[j] in names.get(k,set()):
                        head_mod[k].add(tuple(after[:j]))
                        break
                for size in (1,2,3):
                    if len(before)>=size:support[k].add(('left',*before[-size:]))
                    if len(after)>=size:support[k].add(('right',*after[:size]))
    for h in hints:
        if not h.get('teacher_id') or not h.get('verifier_id'):continue
        key=h['guard']
        if key in GUARDS:anchor(key,h['positive'],h['teacher_id'])
        if h.get('negative'):neg[key].add(tuple(normalize(tokens_only(h['negative']),names)))
        if h.get('unknown'):neg[key].add(tuple(normalize(tokens_only(h['unknown']),names)))
    # A minimal risk expression is licensed as a veto only. It never supplies a fact.
    positives=set().union(*(fragments(pat) for pat in segok)) if segok else set()
    for g,patterns in neg.items():
        for p in patterns:
            for k in fragments(p,3):
                if k not in positives and set(k)-GENERIC and any(w not in legal and not w.startswith(('#','@')) for w in k):
                    issue.add(k)
    return dict(modifiers={k:[list(p) for p in sorted(v) if p] for k,v in head_mod.items()},names={k:sorted(v) for k,v in names.items()}, facts={g:[[list(p),i] for p,ids in v.items() for i in sorted(ids)] for g,v in pos.items()},
                accepted=[[list(p),i] for p,i in segok.items()], denied=[list(p) for p in sorted(issue)],
                terms=sorted(legal), roles={k:[list(p) for p in sorted(v)] for k,v in support.items()},
                lexicon={k:[[tokens_only(t),uid] for t,uid in pairs] for k,pairs in lexicon.items()},goals=[list(p) for p in query])

class Predicates:
    def __init__(self,data):
        self.data=data
        self.names={k:set(v) for k,v in data['names'].items()}
        self.facts={k:[(tuple(p),u) for p,u in v] for k,v in data['facts'].items()}
        self.allowed={tuple(p):u for p,u in data['accepted']}
        self.denied=set(tuple(p) for p in data['denied'])
        self.terms=set(data['terms'])
        self.modifiers={k:{tuple(p) for p in v} for k,v in data['modifiers'].items()}
        self.roles={k:set(tuple(p) for p in v) for k,v in data['roles'].items()}
        self.lex={k:[(tuple(p),u) for p,u in v if p] for k,v in data['lexicon'].items()}
        self.hazards={p for p,_ in self.lex.get('hazard',())}
        self.learnt_adjectives=defaultdict(set)
        for guard,items in self.facts.items():
            for p,cert in items:
                for j,w in enumerate(p):
                    if w.startswith('@') and j:
                        self.learnt_adjectives[guard].add((p[j-1],w,cert))
        self.atoms={k:unanimous_atoms(v) for k,v in self.facts.items()}
        self.territory=set().union(*(set(p) for p in self.allowed))
        self.operators=set().union(*(set(t) for group in self.lex.values() for t,_ in group)) if self.lex else set()
        self.selection={w for phrase,_ in self.lex.get('selection',()) for w in phrase}
        self.shapes={g:[(grammatical(p),uid) for p,uid in pairs] for g,pairs in self.facts.items()}
        self.witness_terms=defaultdict(dict)
        for g,pairs in self.facts.items():
            for p,uid in pairs:
                for w in p:
                    if w.startswith(('@','#')) or w in GENERIC|UNIVERSAL|POLARITY:continue
                    self.witness_terms[g].setdefault(w,set()).add(uid)
        for phrase,_ in self.lex.get('obligatory',()):
            self.operators.update(phrase)
        self.counted_heads=self.names['slots']|self.names['choices']|self.names.get('outcomes',set())
        self.predicate_clauses={g:[] for g in GUARDS}
        for g,items in self.facts.items():
            for p,uid in items:
                for i,w in enumerate(p):
                    if w=='be' and i>0 and i+1<len(p) and p[i+1] not in GENERIC|POLARITY:
                        self.predicate_clauses[g].append((p[i-1:i+2],uid))
        self.finite={g:{w for p,_ in self.facts[g] for w in p if w not in GENERIC and w.isalpha()} for g in GUARDS}
        self.prefixes=set()
        for p,_ in self.facts.get('total_count',()):
            if p:self.prefixes.add(p[:2] if p[0]=='how' else p[:1])
        self.goal_words=set().union(*(set(p) for p,_ in self.facts.get('total_count',()))) if self.facts.get('total_count') else set()

    def evidence(self,seg,names):
        seq=[w for w,_,_ in seg]; norm=normalize(seq,names); result={}
        for guard,items in self.facts.items():
            for p,uid in items:
                if contained(norm,p):
                    result.setdefault(guard,(uid,'grounded predicate',p))
        for label,guard in [('index','ordered'),('sequence','ordered'),('independence','independent_reuse'),
                            ('repeat','independent_reuse'),('obligatory','filled')]:
            for p,uid in self.lex.get(label,()):
                if not contained(seq,p):continue
                i=next(i for i in range(len(seq)-len(p)+1) if tuple(seq[i:i+len(p)])==p)
                # Index adjectives modify an actual bound position; an ordered
                # palette is not proof that exchanging positions changes the result.
                after=norm[len(normalize(seq[:i],names))+len(p):]
                if label=='index' and (not after or after[0]!='@slots'):continue
                if label=='obligatory' and '@slots' not in norm:continue
                if label=='sequence' and not ('@slots' in norm or '@outcomes' in norm or '#' in norm):continue
                if label in ('independence','repeat') and not any(w in ('@slots','@choices','#') for w in norm):continue
                result.setdefault(guard,(uid,'teacher-verified operator',p))
        for g,items in self.predicate_clauses.items():
            for phrase,uid in items:
                if contained(norm,phrase):
                    result.setdefault(g,(uid,'grounded subject and predicate',phrase))
        # A positive statement may carry the full content of a learned guard
        # while using a different inflection, subject noun, article or pronoun.
        for g,items in self.facts.items():
            for phrase,uid in items:
                if len(phrase)<2:continue
                p=[t for t in phrase if t not in PRONOUN|ARTICLES and not t.startswith('@')]
                terms=[t for t in p if t not in GENERIC|POLARITY and t.isalpha()]
                if not terms or len(p)<2:continue
                if len(p)>=3 or (len(terms)>=1 and p[0] in MODALS|PREP and p[-1] not in GENERIC):
                    if contained([t for t in norm if not t.startswith('@') and t not in PRONOUN],p):
                        if not any(t.startswith('@') for t in phrase) or any(t.startswith('@') for t in norm):
                            result.setdefault(g,(uid,'grounded predicate with bound noun',tuple(p)))
        normalized=grammatical(norm)
        for g,pairs in self.shapes.items():
            for shape,uid in pairs:
                if len(shape)>=2 and contained(normalized,shape):
                    result.setdefault(g,(uid,'typed predicate',shape))
        # Lexemes in two distinct, affirmative teacher citations can license a
        # finite predicate of the same type when its grammatical force is intact.
        for term,ids in self.witness_terms['filled'].items():
            if len(ids)<2 or term not in norm or '@slots' not in norm:continue
            if contained(normalized,(term,'∀','@slots')) or contained(normalized,('∀','@slots','must',term)):
                result.setdefault('filled',(sorted(ids)[0],'universal typed predicate',(term,)))
        # Use a shared atom only inside its grammatical role. A naked mention of
        # order, permission, or number is insufficient. Negating/modifying the
        # predicate is checked over the complete clause before the plan can run.
        for g in ('ordered','independent_reuse'):
            for p,ids in self.atoms.get(g,()):
                if not contained(norm,p):continue
                left=next(i for i in range(len(norm)-len(p)+1) if tuple(norm[i:i+len(p)])==p)
                if len(p)==1:
                    w=p[0]
                    if g=='ordered':
                        # It must actually modify a bound position, or have
                        # occurred as a copular predicate of a position.
                        licensed=any((contained(old,(w,'@slots')) and contained(norm,(w,'@slots')))
                                     or (contained(old,('@slots','be',w)) and contained(norm,('@slots','be',w)))
                                     for old,_ in self.facts[g])
                    else:
                        # Isolated stems shared with a denial need their grammatical
                        # scope; adverbial modifiers of the assignment are preserved.
                        licensed=w.endswith('ly') and ('@slots' in norm or '@choices' in norm or '#' in norm)
                    if not licensed:continue
                elif all(not (w.startswith('@') or w in MODALS or w in PREP or w=='be') for w in p):
                    continue
                result.setdefault(g,(ids[0],'independent teacher witnesses',p))
        # A productive per-position statement can assert mandatory occupancy
        # through an ordinary declarative selection (without a modal allowing
        # omission). Require the singular filler and both typed arguments.
        gram=set(norm); universal=bool(gram&UNIVERSAL)
        if universal and '@slots' in gram and '@choices' in gram and '#1' in seq and not gram&(MODALS-{'must','shall'}):
            heads=set(self.selection)|self.finite['filled']
            op=next((w for w in norm if w in heads and w not in UNIVERSAL and w not in GENERIC),None)
            if op:
                owner=next((uid for p,uid in self.facts['filled'] if op in p),None)
                owner=owner or next((uid for p,uid in self.lex.get('selection',()) if op in p),None)
                if owner:result.setdefault('filled',(owner,'universal, single selection',(op,)))
        # A universal position, assigned exactly one of a bounded set by a
        # verified selection verb, entails required occupancy. Explicit scope
        # qualifications/other cardinalities have their own checks in inspect().
        if (set(norm)&UNIVERSAL and ('@slots' in norm or '#' in norm) and
            (any(w=='#1' for w in seq) or '@choices' in norm) and set(norm)&self.selection and
            not (set(norm)&(MODALS-{'must','shall'}))):
            head=next(w for w in norm if w in self.selection)
            uid=next(uid for t,uid in self.lex['selection'] if head in t)
            result.setdefault('filled',(uid,'universal assignment',(head,)))
        return norm,result

    def identities(self,seq,bound):
        names={k:set(v) for k,v in self.names.items()}
        for k in ROLES:
            n=bound[k]; idx=next((i for i,t in enumerate(seq) if t[1]==n['start']),None)
            if idx is None:continue
            tail=[w for w,_,_ in seq[idx+1:idx+5]]
            for j,w in enumerate(tail):
                if not w.isalpha() or w in GENERIC or w in POLARITY:break
                # Extend an unseen argument class only from the numeric source.
                if j+1<len(tail) and (tail[j+1] in names.get(k,set()) or w in self.operators or
                    any(w==adj for adj,_,_ in self.learnt_adjectives.get('ordered',()))):continue
                if w not in set.union(*[v for key,v in names.items() if key!=k]):
                    names.setdefault(k,set()).add(w)
                break
        return names

    def numeric(self,text):
        ns=number_spans(text)
        if not (2<=len(ns)<=5):return None
        groups=spans(tokenize(text)); candidates={k:[] for k in ROLES}
        for s in ns:
            group=next(g for g in groups if any(w[1]==s['start'] for w in g)); at=next(i for i,w in enumerate(group) if w[1]==s['start'])
            left=[t[0] for t in group[:at]];right=[t[0] for t in group[at+1:]]; scores={}
            for k in ROLES:
                scores[k]=0
                for n in (1,2,3):
                    for side,sl in [('left',left[-n:]),('right',right[:n])]:
                        if len(sl)==n and (side,*sl) in self.roles.get(k,set()):
                            scores[k]+=n*n
                if right and right[0] in self.names.get(k,set()):scores[k]+=8
                for tag in self.modifiers.get(k,()):
                    if tuple(right[:len(tag)])==tag and len(right)>len(tag):
                        scores[k]+=4
                        if right[len(tag)] in self.names.get(k,set()):scores[k]+=8
            for k in ROLES:
                other=next(x for x in ROLES if x!=k)
                if scores[k]>=3 and scores[k]>scores[other]:candidates[k].append((scores[k]-scores[other],s))
        result={}
        for k,cs in candidates.items():
            cs.sort(key=lambda x:-x[0])
            if not cs or len(cs)>1 and cs[0][0]==cs[1][0]:return None
            result[k]=cs[0][1]
        if any(x['start'] not in (result['choices']['start'],result['slots']['start']) and x['value']!=1 for x in ns):return None
        try:return Dimensions(result['choices']['value'],result['slots']['value']),result
        except ValueError:return None

    def enumeration(self,text):
        tokens=tokenize(text); numbers=number_spans(text)
        slots=[n for n in numbers if 1<n['value']<=16]
        if len(slots)!=1 or any(n['value']!=1 and n!=slots[0] for n in numbers):return None
        slot=slots[0]; pos=next(i for i,t in enumerate(tokens) if t[1]==slot['start'])
        right=[w for w,_,_ in tokens[pos+1:pos+5]]
        candidates=self.names.get('slots',set())
        typed=right and right[0] in candidates or any(tuple(right[:len(tag)])==tag and len(right)>len(tag) and right[len(tag)] in candidates
                    for tag in self.modifiers.get('slots',()))
        if not typed:return None
        hits=[]
        for i,(w,_,_) in enumerate(tokens):
            if w!='or' or i==0 or i+1>=len(tokens):continue
            stop=i+1+(tokens[i+1][0] in ARTICLES)
            j=i-1
            if tokens[j][0]==',':j-=1
            if stop>=len(tokens) or j<0:continue
            options=[tokens[stop][0],tokens[j][0]]
            if stop+1<len(tokens) and tokens[stop+1][0] not in BOUNDARY|{'and'}:continue
            first=j
            while first>2:
                k=first-1
                if tokens[k][0] in ARTICLES:k-=1
                if k<=0 or tokens[k][0]!=',':break
                k-=1
                if not tokens[k][0].isalpha():break
                options.append(tokens[k][0]);first=k
            previous=[w for w,_,_ in tokens[max(0,first-4):first]]
            if not previous or not (set(previous)&(self.selection|self.finite['filled']|{'either'})):continue
            if len(set(options))!=len(options) or not all(w.isalpha() and w not in GENERIC|POLARITY for w in options):continue
            hits.append(dict(start=tokens[first][1],end=tokens[stop][2],value=len(options),
                            text=text[tokens[first][1]:tokens[stop][2]],members=options))
        if len(hits)!=1 or not (2<=hits[0]['value']<=32):return None
        return Dimensions(hits[0]['value'],slot['value']),{'choices':hits[0],'slots':slot}

    def inspect(self,text,roles=None):
        if not isinstance(text,str) or len(text)>650:return None,{'stop':'length'}
        ts=tokenize(text); groups=spans(ts)
        binding=roles if roles is not None else self.numeric(text) or self.enumeration(text)
        if not binding:return None,{'stop':'operands'}
        dims,raw=binding
        if roles is not None:
            local=self.numeric(text)
            if not local or any((local[1][k]['start'],local[1][k]['end'])!=(raw[k]['start'],raw[k]['end']) for k in ROLES):
                return None,{'stop':'no second role witness'}
        names=self.identities(ts,raw)
        enumerated=raw['choices'].get('members',())
        if enumerated:names.setdefault('choices',set()).update(enumerated)
        # A noun named as the completed result by the request can vary with the
        # domain. Establish it from a previously verified interrogative prefix.
        for group in groups:
            before=[w for w,_,_ in group]
            previous={y[0] for other in groups if other!=group for y in other}
            if any(before[:len(p)]==list(p) for p in self.prefixes):
                for w in before[2:5]:
                    if not w.isalpha() or w in GENERIC:break
                    if w in names.get('choices',()) or w in names.get('slots',()):break
                    if w in names.get('outcomes',()) or (w not in self.goal_words and w in previous):
                        names.setdefault('outcomes',set()).add(w);break
        joined={};details=[]; goals=0
        for seg in groups:
            seq=[w for w,_,_ in seg];norm,facts=self.evidence(seg,names)
            admitted=tuple(norm) in self.allowed
            fragments_present=fragments(norm,4)
            # A complete witnessed affirmative clause may explicitly prohibit a
            # blank, for instance. A surrounding unknown exception still defers.
            safe_polarity=bool(facts and any(tuple(norm)==p for g in self.facts.values() for p,_ in g))
            if not (admitted or safe_polarity) and (set(seq)&POLARITY or self.denied & fragments_present or self.hazards & fragments_present):
                return None,dict(stop='unlicensed modifier',clause=seq,danger=sorted(set(seq)&POLARITY),learned=sorted(self.denied&fragments_present),hazard=sorted(self.hazards&fragments_present))
            starts=any(tuple(norm[:len(p)])==p for p in self.prefixes)
            if starts:
                goals+=1
                # An output filter can change the answer even when every process
                # condition is known. Preserve ALL goal words after typing nouns.
                if '@outcomes' in norm and not set(norm)&{'@choices','@slots'} and all(w in self.goal_words or w in PRONOUN or w=='@outcomes' for w in norm):
                    facts.setdefault('total_count',('typed goal','complete output question',tuple(norm)))
            if 'total_count' in facts and not starts and not admitted:return None,dict(stop='embedded goal',clause=seq)
            # Every clause must carry a role, a wholly recognised premise, or a
            # witnessed mathematical fact. An additional unsupported assertion defers.
            numeric_here=any(seg[0][1]<=v['start']<=seg[-1][2] for v in raw.values())
            if not(facts or numeric_here or admitted or (seq[0] in PREP and all(w in PREP|ARTICLES or w in concrete_words()["concrete"] for w in seq))):
                return None,dict(stop='unsupported statement',clause=seq)
            environmental=set()
            # New context nouns/verbs may describe *where* the supplied numeric
            # parameters come from. Their grammatical location must be consistent
            # with that role; an extra assertion after the parameters remains unbound.
            if numeric_here:
                first=min((i for i,x in enumerate(seq) if x.startswith('#')),default=len(seq))
                for i,w in enumerate(seq):
                    name_role=(i<first and (i==0 or seq[i-1] in ARTICLES|PREP or any(v in ARTICLES for v in seq[:i]))
                               or i>0 and (seq[i-1] in PREP|ARTICLES or seq[i-1].startswith('#')))
                    if name_role and w in concrete_words()['concrete']:environmental.add(w)
                    if i>1 and seq[i-2] in PREP|ARTICLES and w in concrete_words()['concrete'] and seq[i-1] in self.territory:environmental.add(w)
                    if i<first and i>0 and w in concrete_words()['action']:environmental.add(w)
                    # An unseen proper or compound subject is substitutable only
                    # before an attested predication about the number of positions.
                    if i>0 and seq[i-1] in ARTICLES and i+1<first and (seq[i+1] in self.territory or seq[i+1] in concrete_words()['action']) and w.isalpha():
                        environmental.add(w)
            unknown=[w for w in norm if w.isalpha() and w not in self.terms and w not in GENERIC
                     and w not in self.operators and w not in environmental]
            if seq[0] in PREP and all(w in PREP|ARTICLES or w in concrete_words()['concrete'] for w in seq):
                unknown=[]
            if unknown and not admitted:
                return None,dict(stop='unexplained predicate or modifier',words=unknown,clause=seq)
            if starts and not admitted and ('@outcomes' not in norm or set(norm)&{'@choices','@slots'} or set(norm)-self.goal_words-PRONOUN-{'@outcomes'}):
                return None,dict(stop='unverified output requirement',clause=seq)
            joined.update(facts);details.append(dict(span=[seg[0][1],seg[-1][2]],guards=sorted(facts),numeric=numeric_here,known=admitted))
        if len(joined)!=len(GUARDS) or goals!=1:
            return None,dict(stop='unproven conditions',missing=sorted(set(GUARDS)-set(joined)),goals=goals,clauses=details)
        return dims,dict(kind='learned_count_predicates',verified_guards={k:{'teacher_record':v[0],'proof':v[1],'predicate':list(v[2])} for k,v in joined.items()},
                         clauses=details,**raw)
