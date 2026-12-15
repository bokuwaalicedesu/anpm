"""Close each proposition over numerical roles, goal and teacher-certified predicate types."""
from collections import defaultdict
import re
from moc_count_meaning import (ARTICLES,PREP,PRONOUN,MODALS,POLARITY,UNIVERSAL,GENERIC,BOUNDARY,
    ROLES,GUARDS,Predicates,stem,tokenize,spans,normalize,grammatical,concrete_words,contained)
from moc_choice_role_forms import number_spans
from moc_repeated_choices import Dimensions

VERSION='count-proposition-composition-v2'
CONDITIONAL={'whether','unless','otherwise','despite','if','nor','provided','except','instead','when','whose','unles','although'}
EXTREME={'more','least','most','fewer','less','than'}
UNCERTAIN={'perhaps','maybe','unsure','possibly','unknown','uncertain'}
RELATIVE={'which','whose','where','that','when','if','provided','except'}
# Learned old sources occasionally highlight only a placeholder. A positional
# numeral alone cannot prove that all positions are filled, ordered or reusable.
def meaningful(proof):
    words=set(proof[2])
    return any(w.isalpha() and w not in GENERIC|UNIVERSAL for w in words)

def learn(rows,operator_bank,contrasts,actions=(),widths=()):
    from moc_count_scope import _literal
    quoted=defaultdict(list);negative=defaultdict(list); operators=defaultdict(dict);copulas=[]
    goals=defaultdict(set); licensed=defaultdict(set); guards=defaultdict(set)
    for row in rows:
        q=row['prompt'];a=row['annotation'];uid=row['label_id']
        for g in GUARDS:
            exact=a.get(g+'_evidence','')
            if not exact or _literal(q,exact) is None:continue
            if row['qualified']:
                quoted[g].append([exact,uid])
            elif not a[g]:
                negative[g].append([exact,uid])
        if not row['qualified']:continue
        for group in spans(tokenize(q)):
            s,e=group[0][1],group[-1][2]
            words=[t[0] for t in group];text=q[s:e]
            if a.get('total_count_evidence'):
                goal=_literal(q,a['total_count_evidence'])
                if goal and s<=goal[0]<=e:
                    goals['opening'].add(tuple(words[:2]));goals['words'].update(words)
                    for i,w in enumerate(words):
                        if w in ('can','could','do','might','may','would','will','be','have'):
                            goals['modal'].add(w)
                            goals['after'].update(words[i+1:])
                    goals['opening'].add(tuple(words[:1])) if len(words)>0 and words[0]!='how' else None
            for guard in GUARDS:
                quote=_literal(q,a.get(guard+'_evidence',''))
                if quote and s<=quote[0]<=e:
                    guards[guard].update(words)
            for guard in GUARDS[:-1]:
                literal=_literal(q,a.get(guard+'_evidence',''))
                if not literal or not s<=literal[0]<=e:continue
                if 'be' in words:
                    t=words.index('be')
                    if t>0 and t<len(words)-1:
                        head=[x for x in words[:t] if x not in GENERIC|UNIVERSAL and x.isalpha()]
                        pred=[x for x in words[t+1:] if x not in GENERIC and x.isalpha()]
                        if head and pred and not set(words)&(POLARITY|CONDITIONAL):
                            copulas.append([guard,head,pred,uid])
    for k,v in operator_bank.items():
        for r in v:operators[k][stem(r['term'])]=r['checks'][-1]
    return dict(widths=list(widths),actions=list(actions),copulas=copulas,operators={k:list(v.items()) for k,v in operators.items()},
                contrasts=contrasts,goals={k:sorted(v) for k,v in goals.items()},scope_words={k:sorted(v) for k,v in guards.items()},
                quotes=dict(quoted),negative=dict(negative))

class Relations:
    def __init__(self,base,extra):
        self.base=base
        self.copulas=extra.get("copulas",[])
        self.widths={(stem(x['unit']),stem(x['output'])):x['checks'][-1] for x in extra.get('widths',())}
        self.actions={(stem(x['verb']),stem(x['noun'])):x['checks'][-1] for x in extra.get('actions',())}
        self.core=[]
        for guard,examples in extra['quotes'].items():
            for text,uid in examples:
                seq=[t[0] for t in tokenize(text) if t[0] not in ARTICLES]
                if 'of' not in seq:continue
                cut=seq.index('of')
                if cut<1:continue
                end=cut+1
                while end<len(seq) and (seq[end].startswith('#') or seq[end] in UNIVERSAL):end+=1
                if end+1>=len(seq) or not any(seq[end] in vs for vs in base.names.values()):continue
                head=seq[:cut]+seq[end+1:]
                if len(head)>=2:self.core.append((guard,tuple(head),uid))
        self.words={k:set(v) for k,v in extra['scope_words'].items()}
        self.operators={k:dict(v) for k,v in extra['operators'].items()}
        self.openings={tuple(p) for p in extra['goals']['opening']}
        self.goal_words=set(extra['goals']['words'])
        self.output_predicates=set(extra['goals'].get('after',()))
        self.negatives=defaultdict(list)
        self.positive=defaultdict(list)
        self.vocabulary=set()
        # Keep every signed frame separate. Opposite and undecided statements
        # never enter the affirmative inventory.
        for kind,target in [('quotes',self.positive),('negative',self.negatives)]:
            for g,examples in extra[kind].items():
                for text,uid in examples:
                    seq=[w for w,_,_ in tokenize(text) if w.isalpha() or w.startswith('#')]
                    target[g].append((seq,uid))
                    if kind=='quotes':self.vocabulary.update(seq)
        for row in extra['contrasts']:
            g=row['guard'];nouns={stem(v):'@'+t for v,t in zip(row['type_nouns'],('slots','choices','outcomes'))}
            for i,(text,target) in enumerate([(row['phrase'],self.positive),(row['contrary'],self.negatives)]):
                for seg in spans(tokenize(text)):
                    seq=[nouns.get(w,w) for w,_,_ in seg if w not in ARTICLES]
                    # A piece of a split sentence need not express the complete guard.
                    if len(spans(tokenize(text)))!=1:continue
                    target[g].append((seq,row['verifier_ids'][-1]))
                    if not i:self.vocabulary.update(seq)
        self.entity=set().union(*base.names.values())

    def read(self,text,roles):
        if not roles:return None,{'stop':'no bound roles'}
        dims,raw=roles
        ts=tokenize(text);groups=spans(ts)
        if not 1<=len(groups)<=18:return None,{'stop':'clause count'}
        if text.count('?')>1 or ('?' in text and text.rsplit('?',1)[1].strip(' .!')):return None,{'stop':'secondary goal'}
        names=self.base.identities(ts,raw)
        if raw['choices'].get('members'): names.setdefault('choices',set()).update(raw['choices']['members'])
        local={k:set() for k in ROLES}
        for role,r in raw.items():
            matching=next((i for i,t in enumerate(ts) if t[1]==r.get('start')),None)
            if matching is not None:
                window=[]
                for w,start,end in ts[matching+1:matching+5]:
                    word=text[start:end].casefold()
                    if not w.isalpha() or w in GENERIC|POLARITY or w.startswith('#'):break
                    window.append((w,word))
                # A noun with a shared attested qualifier is the denotation;
                # inflected participles before it do not name a position.
                qualifiers=set().union(*(set(tag) for tag in self.base.modifiers.get(role,())))
                selected=next((w for j,(w,surface) in enumerate(window)
                    if (j==len(window)-1 or not (w in qualifiers or surface.endswith(('ed','ing','al','ous'))))
                    and (w in names[role] or w in concrete_words()['concrete'])),None)
                if selected:
                    local[role].add(selected)
                    names[role].add(selected)
        # Resolve the declared role head locally even when the same English noun
        # was used for the other role in another domain.
        for k,v in local.items():
            for noun in v:
                for alt in ROLES:
                    if alt!=k and noun not in local[alt]:names[alt].discard(noun)
        earlier=set(); matched={};ledger=[]; n_goals=0
        for seg in groups:
            seq=[t[0] for t in seg];norm,facts=self.base.evidence(seg,names)
            facts={g:v for g,v in facts.items() if meaningful(v) and g!='total_count'}
            # The same object can be mentioned in an unrelated action. A bare
            # identity modifier cannot license repeat selection.
            reuse=facts.get('independent_reuse')
            if reuse and reuse[1]=='independent teacher witnesses' and set(reuse[2])<=({'@choices','@slots'}|self.operators.get('collective',{}).keys()):
                del facts['independent_reuse']
            for g,frame,uid in self.core:
                full=tuple(w for w in seq if w not in ARTICLES)
                if full==frame:
                    facts[g]=(uid,'predicate with its bound nominal complement implicit',frame)
            direct=tuple(norm) in self.base.allowed
            packed=tuple(grammatical(norm));body=set(seq)
            active=[k for k,v in raw.items() if v.get('start',-1) in range(seg[0][1],seg[-1][2]+1)]
            # Negative/conditional scope must have its own affirmative whole-clause
            # witness, including its scope and the values of its non-operand numerals.
            if body&(POLARITY|CONDITIONAL|EXTREME|UNCERTAIN):
                if not direct:return None,dict(stop='modifier without complete witness',clause=seq)
            for g,neg in self.negatives.items():
                for clause,_ in neg:
                    if len(clause)>=2 and (contained(seq,clause) or contained(norm,clause)):
                        return None,dict(stop='opposite predicate',guard=g)
            for g,examples in self.positive.items():
                for original,uid in examples:
                    if len(original)>=2 and list(packed)==list(grammatical(original)):
                        facts[g]=(uid,'entire certified proposition',tuple(original))
            # Port-bound predicates from concrete counterfactuals. A nominal
            # category licenses only its own formal property.
            for term in body:
                cls=self.operators
                if term in cls.get('position',{}) and any(contained(seq,(term,s)) for s in names['slots']):
                    facts['ordered']=(cls['position'][term],'different labelled positions',(term,))
                if term in cls.get('reuse_verb',{}) and body&{'may','can','could'} and body&(names['choices']|local['choices']):
                    facts['independent_reuse']=(cls['reuse_verb'][term],'permitted repeated alternative',(term,))
                if term in cls.get('mandatory',{}) and '@slots' in norm:
                    facts['filled']=(cls['mandatory'][term],'required position',(term,))
                if term in cls.get('unlimited',{}) and body&(names['choices']|local['choices']):
                    facts['independent_reuse']=(cls['unlimited'][term],'unlimited alternative',(term,))
            if 'be' in seq:
                cp=seq.index('be'); subj=set(seq[:cp]);predicate=set(seq[cp+1:])
                for g,heads,props,uid in self.copulas:
                    if set(props)<=predicate and set(heads)<=subj:
                        facts.setdefault(g,(uid,'grounded subject, property and referent',tuple(props)))
            facts.update(self.modality(seq,norm,names))
            for term,uid in self.base.lex.get('sequence',()):
                if len(term)!=1 or term[0] not in seq:continue
                # A completed finite sequence explicitly given its length has
                # one entry at every ordered position. Its actual length comes
                # from the independent slot binder.
                if 'slots' in active and any(contained(seq,(term[0],'of',t[0],s)) for t in seg
                        if t[1]==raw['slots'].get('start') for s in names['slots']):
                    for g in ('ordered','filled'):facts[g]=(uid,'sequence with stated length',term)
            if 'slots' in active:
                offset=raw['slots']['start']
                next_span=next((n for n in number_spans(text) if n['start']==offset),None)
                compound=next_span and re.match(r'-([A-Za-z]+)\b',text[next_span['end']:])
                if compound:
                    unit=stem(compound.group(1))
                    for (u,o),uid in self.widths.items():
                        if u==unit and o in seq[seq.index(unit)+1:]:
                            facts['filled']=(uid,'fixed width of the requested object',(unit,o))
            # One assignment for each bound position is itself an explicit
            # occupancy constraint. A possible or optional event never suffices.
            universal=bool(body&UNIVERSAL)
            if universal and '@slots' in norm and ('@choices' in norm or '#1' in body) and not body&(MODALS-{'must','shall'}):
                verbs=self.base.selection|self.words['filled']&self.words['independent_reuse']
                finite=next((w for w in body&verbs if w.isalpha() and w not in GENERIC|UNIVERSAL|self.entity),None)
                if finite and '#1' in body:
                    uid=next((uid for p,uid in self.positive['filled'] if finite in p),None)
                    if uid:facts['filled']=(uid,'one alternative at each place',(finite,))
            starts=next((p for p in self.openings if seq[:len(p)]==list(p)),None)
            if starts:
                n_goals+=1
                if n_goals>1:return None,dict(stop='multiple requested results')
                goal=self.goal(seq,norm,earlier,names,local,direct)
                if goal is None:return None,dict(stop='unsupported result or restriction',clause=seq)
                facts['total_count']=('teacher-grounded goal syntax','output cardinality',(goal,))
                if goal in self.operators.get('ordered_output',{}):
                    facts['ordered']=(self.operators['ordered_output'][goal],'ordered output type',(goal,))
            elif not direct and not self.covered(seq,norm,facts,active,names,earlier):
                return None,dict(stop='unaccounted clause',facts=sorted(facts),clause=seq)
            matched.update(facts);earlier.update(seq)
            ledger.append(dict(span=[seg[0][1],seg[-1][2]],roles=active,guards=sorted(facts)))
        if n_goals!=1 or set(matched)!=set(GUARDS):
            return None,dict(stop='missing predicate',missing=sorted(set(GUARDS)-set(matched)),goals=n_goals,ledger=ledger)
        return dims,dict(kind='learned_count_relations',verified_guards={k:{'teacher_record':v[0],'proof':v[1],'pattern':list(v[2])} for k,v in matched.items()},clauses=ledger,**raw)

    def modality(self,seq,norm,names):
        body=set(seq);out={}
        def terms(k):return body&self.operators.get(k,{}).keys()
        def witness(k,ws,gloss):
            w=sorted(ws)[0]
            out['independent_reuse']=(self.operators[k][w],gloss,(w,))
        # A nominalized event with explicit permission has the same modality as
        # an affirmative modal verb. Both lexemes have independent intervention receipts.
        if terms('repeat_noun') and terms('permission') and len([w for w in seq if w not in GENERIC])<=4:
            witness('repeat_noun',terms('repeat_noun'),'explicit permission for recurrence')
        if terms('occurrences') and terms('many') and body&{'may','can','could'} and terms('collective'):
            act=next(((v,n,uid) for (v,n),uid in self.actions.items() if v in body and n in body&names['choices']),None)
            if act:
                out['independent_reuse']=(act[2],'permitted multiple entries of the same alternative',(act[0],act[1]))

        if terms('persistence') and terms('availability') and body&names['choices']:
            witness('persistence',terms('persistence'),'availability of the alternative persists')
        # In "any X at every Y", the two universal quantifiers bind separately.
        # Do not infer reuse when the scope covers just one position or one alternative.
        universe=UNIVERSAL|{'any'}
        quantified=set()
        for i,w in enumerate(seq[:-1]):
            if w not in universe:continue
            pos=i+1
            if seq[pos]=='of' and pos+1<len(seq):pos+=1
            if seq[pos] in ARTICLES and pos+1<len(seq):pos+=1
            entity=seq[pos]
            for k in ROLES:
                if entity in names[k]:quantified.add(k)
        if quantified==set(ROLES) and body&(MODALS|{'be'}) and not body&POLARITY:
            action=next((v for v in seq if v in self.base.selection or v in self.words['independent_reuse']-GENERIC-universe-self.entity),None)
            if action:
                uid=next((uid for pat,uid in self.positive['independent_reuse'] if action in pat),None)
                if uid:out['independent_reuse']=(uid,'unrestricted quantified assignment',(action,))
        return out

    def goal(self,seq,norm,earlier,names,local,direct):
        if direct and any(contained(norm,p) for p,_ in self.base.facts['total_count']):
            match=next((w for w in seq if w in names.get('outcomes',set())),None)
            return match or 'complete outcomes'
        if set(seq)&(RELATIVE|EXTREME|POLARITY|UNCERTAIN):return None
        # Object before a modal or a copula is the thing whose cardinality is asked.
        stop=next((i for i,w in enumerate(seq[1:],1) if w in MODALS|{'be','do','have'}),len(seq))
        local_inputs=set().union(*local.values()); lead=seq[1:stop]
        heads=[w for w in lead if w in names.get('outcomes',()) or w in self.operators.get('ordered_output',{}) or
               w in earlier and w in concrete_words()['concrete']]
        # An output-type noun attested in a teacher question may be qualified by
        # a topic already introduced here. The noun naming a bound input is vetoed.
        if lead and lead[-1] in self.goal_words and lead[-1] not in GENERIC and any(w in earlier for w in lead[:-1]):
            heads.append(lead[-1])
        if not heads:return None
        target=heads[-1];ix=seq.index(target)
        if target in local_inputs:return None
        if any(w not in self.goal_words|self.entity|GENERIC|earlier and w!=target for w in seq[:ix]):return None
        tail=seq[ix+1:]
        tail_allowed=self.goal_words|self.output_predicates|GENERIC|earlier|self.operators.get('request_verb',{}).keys()
        if len(tail)>=3 and tail[0] in MODALS and tail[-1] in tail_allowed:
            tail_allowed|={w for w in tail[1:-1] if w in concrete_words()['concrete']}
        if any(w.isalpha() and w not in tail_allowed for w in tail):return None
        if set(seq[ix+1:])&local_inputs:return None
        return target

    def covered(self,seq,norm,facts,active,names,earlier):
        body=set(seq)
        if not body or not active and not facts:
            # A setting can be introduced as a locative noun phrase. A finite
            # embedded assertion or restrictor must have its own evidence.
            return bool(seq and seq[0] in PREP and all(w in GENERIC or w in concrete_words()['concrete'] for w in seq))
        if body&RELATIVE:return False
        scope={x for g in facts for x in self.words[g]}
        covered=scope|GENERIC|self.vocabulary|set().union(*names.values())|self.base.operators
        covered.update(w for v in self.operators.values() for w in v)
        covered.update(w for v in facts.values() for w in v[2] if w.isalpha())
        covered.update(w for w in earlier if w in concrete_words()['concrete'])
        # A descriptive noun modifier attached to the typed input name stays
        # in scope provided its action and modality have already been accounted for.
        covered.update(w for i,w in enumerate(seq[:-1]) if seq[i+1] in self.entity and w in concrete_words()['concrete'])
        unknown={w for w in body if w.isalpha() and w not in covered}
        if not unknown:return True
        if active:
            # A context subject or a verb introducing numerical dimensions
            # cannot by itself grant any of the four graph conditions.
            ids=[i for i,w in enumerate(seq) if w.startswith('#')]
            first=min(ids,default=0)
            unknown={w for w in unknown if not (w in concrete_words()['concrete'] or (seq.index(w)<first and w in concrete_words()['action']))}
        return not unknown
