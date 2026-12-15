"""Learn operand roles from verified spans. A proposal by itself supplies no counting permission."""
from itertools import permutations


from moc_choice_role_forms import number_spans
from moc_count_scope import words
from moc_repeated_choices import Dimensions

PORTS = ('choices', 'slots', 'other')
# Closed-class function words keep the syntax of a new noun phrase visible to
# the inducing algorithm. No word in this list has a fixed counting role.
FUNCTION = frozenset(('a an the some any each every all both no this that these those and or but if whether '
                      'to of in at on from for with into by as than per over within without is are was were '
                      'be has have had can may must will do does it its they their there how many what which '
                      'up out again not only one another more where across when then').split())

def _view(prompt):
    toks = words(prompt)
    spans = number_spans(prompt)
    positions = {w.start:i for i,w in enumerate(toks)}
    return toks, [(x,positions[x['start']]) for x in spans if x['start'] in positions]

def _features(tokens, pos, names):
    text = [w.text for w in tokens]
    def shape(w):
        if w.startswith('#'):
            return '$'
        if w in names:
            return '@'+names[w]
        return w if w in FUNCTION or not w.isalpha() else '*'
    def number(w):
        return '$' if w.startswith('#') else w
    f = {}
    for side, direction in (('L',-1),('R',1)):
        seq = []
        for offset in range(1,8):
            idx = pos + direction*offset
            if not 0<=idx<len(text) or text[idx] in '.,;?!':
                break
            seq.append(text[idx])
        for span in range(1,min(4,len(seq))+1):
            f[side+' '+str(span)+' '+' '.join(map(number,seq[:span]))] = 1.25
            f[side+'~'+' '.join(map(shape,seq[:span]))] = .8
        for n,w in enumerate(seq):
            f[side+str(n)+' '+number(w)] = 1/(1+.25*n)
        # Anaphora can carry a semantic relation in a different sentence.
        if direction==1:
            for h,head in enumerate(seq[:3]):
                if head in FUNCTION or not head.isalpha():
                    continue
                for i,w in enumerate(text):
                    if w!=head or i==pos+h+1:
                        continue
                    for n in (-2,-1,1,2):
                        if 0<=i+n<len(text):
                            f['co'+str(n)+' '+number(text[i+n])] = .65/(h+1)
        for w in seq[:2]:
            if w in names:
                f[side+' typed '+names[w]] = 1
    if text[pos]=='#1':
        f['unit cardinal'] = 1
    return f

def build(rows):
    import numpy as np
    seen,training,votes=set(),[],{}
    for row in rows:
        if not row.get('qualified'):
            continue
        prompt=row['prompt']
        if prompt in seen:
            continue
        seen.add(prompt)
        spans=row.get('spans',{})
        if not all(spans.get(role) for role in PORTS[:2]):
            continue
        labels={(x['start'],x['end']):role for role in PORTS[:2] if (x:=spans[role])}
        toks,nums=_view(prompt)
        observed={(x['start'],x['end']) for x,_ in nums}
        if len(labels)!=2 or not set(labels)<=observed:
            continue
        training.append((toks,nums,labels))
        for role in PORTS[:2]:
            name=words(row.get('names',{}).get(role+'_noun',''))
            if len(name)==1 and name[0].text.isalpha():
                votes.setdefault(name[0].text,set()).add(role)
    names={w:next(iter(rs)) for w,rs in votes.items() if len(rs)==1}
    examples=[]
    for toks,nums,labels in training:
        for span,pos in nums:
            role=labels.get((span['start'],span['end']),'other')
            examples.append((_features(toks,pos,names),PORTS.index(role)))
    if not examples or set(y for _,y in examples)!=set(range(3)):
        return {}
    keys=sorted(set().union(*(f.keys() for f,_ in examples)))
    idx={k:i for i,k in enumerate(keys)}
    a=np.zeros((len(examples),len(keys)))
    y=np.array([label for _,label in examples])
    for i,(f,_) in enumerate(examples):
        for k,v in f.items():
            a[i,idx[k]]=v
    truth=np.eye(3)[y]
    weights=np.zeros((len(keys),3))
    for _ in range(90):
        logits=a@weights
        pred=np.exp(logits-logits.max(axis=1,keepdims=True))
        pred/=pred.sum(axis=1,keepdims=True)
        weights-=.8*(a.T@(pred-truth)/len(examples)+.026*weights)
    packed=np.rint(weights*64).astype(int)
    return dict(names=names,weights={key:vec.tolist() for key,vec in zip(keys,packed,strict=True) if np.any(vec)},
                teaching_sources=len(training))

def predict(model,prompt):
    if not model:
        return None
    toks,nums=_view(prompt)
    if not 2<=len(nums)<=8:
        return None
    scores=[]
    for _,pos in nums:
        values=[0.,0.,0.]
        for key,v in _features(toks,pos,model['names']).items():
            weights=model['weights'].get(key)
            if weights:
                for k,w in enumerate(weights):
                    values[k]+=w*v/64
        scores.append(values)
    options=[]
    for i,j in permutations(range(len(nums)),2):
        c,s=nums[i][0],nums[j][0]
        if not (2<=c['value']<=32 and 1<=s['value']<=16):
            continue
        unused=set(range(len(nums)))-{i,j}
        if any(nums[k][0]['value']!=1 for k in unused):
            continue
        score=scores[i][0]+scores[j][1]+sum(scores[k][2] for k in unused)
        options.append((score,i,j))
    options.sort(reverse=True)
    if not options:
        return None
    best,i,j=options[0]
    if (len(options)>1 and best-options[1][0]<1 or scores[i][0]-max(scores[i][1:])<.05
            or scores[j][1]-max(scores[j][0],scores[j][2])<.05):
        return None
    return Dimensions(nums[i][0]['value'],nums[j][0]['value']),dict(choices=nums[i][0],slots=nums[j][0])
