"""Induce cardinal argument roles using local syntax and repeated entity mentions."""
from collections import defaultdict
from itertools import permutations

from moc_choice_role_forms import number_spans
from moc_count_operand_context import FUNCTION
from moc_count_scope import words
from moc_repeated_choices import Dimensions

ROLES=('choices','slots','other')
BOUND=frozenset('.?!,;:')
CONNECTORS=FUNCTION|{'my','you','she','he','i','our','am','so','just','exactly'}


def word_views(q, numbers):
    tokens=words(q)
    ix={x.start:i for i,x in enumerate(tokens)}
    raw=[x.text for x in tokens]
    views=[]
    for span in numbers:
        if span['start'] not in ix:return []
        i=ix[span['start']]
        features=[defaultdict(float),defaultdict(float)]
        if span['value']==1:
            for group in features:group['unit numeral']=2.
        def context(pos,direction,limit):
            out=[]
            for j in range(1,limit+1):
                k=pos+direction*j
                if k<0 or k>=len(raw) or raw[k] in BOUND:break
                out.append(raw[k] if not raw[k].startswith('#') else 'NUM')
            return out
        for name,d in (('before',-1),('after',1)):
            side=context(i,d,6)
            for j,w in enumerate(side):
                features[0][f'{name} {j} {w}']+=1.3/(1+j*.3)
            for n in (1,2,3,4):
                seq=side[:n]
                if len(seq)==n:
                    features[0][name+' template '+' '.join(w if w in CONNECTORS|{'NUM'} else '*' for w in seq)]=1.
        # Find the entity using its mention elsewhere, even if separated by a
        # modifier in the source noun phrase. Keep all prospective candidates.
        candidates=context(i,1,3)
        for j,noun in enumerate(candidates):
            if noun=='NUM' or noun in CONNECTORS or not noun.isalpha():continue
            features[1]['entity '+noun]=1.0/(1+.35*j)
            for k,w in enumerate(raw):
                if w!=noun or k==i+j+1:continue
                features[1]['recurs '+str(j)]=1
                for name,d in (('previous',-1),('next',1)):
                    nearby=context(k,d,4)
                    for n in (1,2):
                        if len(nearby)>=n:
                            f=name+'-reference '+' '.join(nearby[:n])
                            features[1][f]=max(features[1][f],1.7/(1+.45*j))
                    for dist,neighbor in enumerate(nearby):
                        features[1][name+' '+str(dist)+' '+neighbor]=1/(1+.45*j+.3*dist)
        views.append(features)
    return views


def train(rows):
    import numpy as np
    examples=[]
    observations=set()
    for r in rows:
        if not r.get('qualified'):continue
        ports=r.get('spans',{})
        if not all(ports.get(x) for x in ROLES[:2]):continue
        ns=number_spans(r['prompt'])
        loc={(v['start'],v['end']):k for k,v in ports.items() if k in ROLES[:2]}
        if len(loc)!=2 or not set(loc)<={(n['start'],n['end']) for n in ns}:continue
        identity=(r['prompt'],tuple(sorted(loc.items())))
        if identity in observations:continue
        observations.add(identity)
        views=word_views(r['prompt'],ns)
        examples.extend((v,ROLES.index(loc.get((n['start'],n['end']),'other'))) for n,v in zip(ns,views))
    if len(examples)<8:return {}
    models=[]
    for view in (0,1):
        vocab=sorted({k for vv,_ in examples for k in vv[view]})
        idx={k:i for i,k in enumerate(vocab)}
        X=np.zeros((len(examples),len(vocab))); Y=np.zeros((len(examples),3))
        for i,(vv,label) in enumerate(examples):
            for k,v in vv[view].items():X[i,idx[k]]=v
            Y[i,label]=1
        weight=np.zeros((len(vocab),3))
        for _ in range(120):
            values=X@weight; probs=np.exp(values-values.max(axis=1,keepdims=True))
            probs/=probs.sum(axis=1,keepdims=True)
            weight-=.75*((X.T@(probs-Y))/len(examples)+.012*weight)
        ints=np.rint(weight*80).astype(int)
        models.append({w:v.tolist() for w,v in zip(vocab,ints) if np.any(v)})
    return {'local':models[0],'entity':models[1],'examples':len(examples)}


def rank(model,q):
    nums=number_spans(q)
    if not model or not 2<=len(nums)<=10:return None
    vectors=word_views(q,nums)
    if len(vectors)!=len(nums):return None
    scores=[]
    for view,field in enumerate(('local','entity')):
        table=[]
        for vec in vectors:
            logit=[0.,0.,0.]
            for key,val in vec[view].items():
                for k,w in enumerate(model[field].get(key,())):logit[k]+=w*val/80
            table.append(logit)
        candidates=[]
        for i,j in permutations(range(len(nums)),2):
            c,s=nums[i]['value'],nums[j]['value']
            if not (2<=c<=32 and 1<=s<=16):continue
            # Other numerals are potentially consequential. Only a unit quantity
            # can be incidental without a separate qualification of its meaning.
            if any(nums[k]['value']!=1 for k in range(len(nums)) if k not in (i,j)):continue
            score=table[i][0]+table[j][1]+sum(t[2] for k,t in enumerate(table) if k not in (i,j))
            candidates.append((score,i,j))
        if not candidates:return None
        scores.append(sorted(candidates,reverse=True))
    (_,i,j),(_,k,l)=[s[0] for s in scores]
    if (i,j)!=(k,l):return None
    margins=[sorted_[0][0]-sorted_[1][0] if len(sorted_)>1 else sorted_[0][0] for sorted_ in scores]
    if min(margins)<.06 or sum(margins)<.65:return None
    return Dimensions(nums[i]['value'],nums[j]['value']),dict(choices=nums[i],slots=nums[j])


def _identity_features(prompt,numbers):
    """Return entity and dependency evidence without using the value of a quantity."""
    tokens=words(prompt)
    loc={t.start:i for i,t in enumerate(tokens)}
    raw=[t.text for t in tokens]
    result=[]
    for number in numbers:
        if number['start'] not in loc:return []
        i=loc[number['start']]
        left=[];right=[]
        for side,direction in ((left,-1),(right,1)):
            for j in range(1,5):
                k=i+j*direction
                if k<0 or k>=len(raw) or raw[k] in BOUND:break
                side.append('NUM' if raw[k].startswith('#') else raw[k])
        feats=set()
        for typ,side in (('L',left),('R',right)):
            for n in (1,2,3):
                if len(side)>=n:feats.add(typ+' '+' '.join(side[:n]))
        for j,noun in enumerate(right[:3]):
            if not noun.isalpha() or noun in CONNECTORS:continue
            for idx,t in enumerate(raw):
                if t!=noun or idx==i+1+j:continue
                before=raw[max(0,idx-3):idx]
                after=raw[idx+1:idx+4]
                for n in (1,2,3):
                    if len(before)>=n:feats.add('referent before '+' '.join(before[-n:]))
                    if len(after)>=n:feats.add('referent after '+' '.join(after[:n]))
        result.append(feats)
    return result


def learn_anchors(rows):
    observations=defaultdict(lambda:defaultdict(set))
    for row in rows:
        if not row.get('qualified'):continue
        spans=row.get('spans',{})
        if not all(spans.get(k) for k in ROLES[:2]):continue
        nums=number_spans(row['prompt'])
        groups=_identity_features(row['prompt'],nums)
        offsets={(spans[k]['start'],spans[k]['end']):k for k in ROLES[:2]}
        if not set(offsets)<={(n['start'],n['end']) for n in nums}:continue
        for span,features in zip(nums,groups):
            role=offsets.get((span['start'],span['end']),'other')
            for term in features:
                observations[term][role].add(row.get('source_group') or row['label_id'])
    anchors={}
    for term,data in observations.items():
        if len(data)==1:
            role,ids=next(iter(data.items()))
            if role in ROLES[:2] and len(ids)>=2:anchors[term]=[role,len(ids)]
    return anchors


def anchored(anchors,prompt):
    # The mathematical application is tested by a different component.
    nums=number_spans(prompt)
    if len(nums)>8:return None
    dims=[j for j,n in enumerate(nums) if n['value']>1]
    if len(dims)!=2:return None
    roles=[]
    features=_identity_features(prompt,nums)
    if not features:return None
    for i in dims:
        possible={anchors[t][0] for t in features[i] if t in anchors}
        if len(possible)>1:return None
        roles.append(next(iter(possible),None))
    if roles==[None,None] or roles[0]==roles[1]:return None
    p=dims[0] if roles[0]=='choices' or roles[1]=='slots' else dims[1]
    j=next(i for i in dims if i!=p)
    if nums[p]['value']>32 or nums[j]['value']>16:return None
    return Dimensions(nums[p]['value'],nums[j]['value']),dict(choices=nums[p],slots=nums[j])
