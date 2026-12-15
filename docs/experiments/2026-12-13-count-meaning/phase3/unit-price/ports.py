"""Compile literal evidence into a whole-request matcher with co-referential named item ports."""
from hashlib import sha256
from fractions import Fraction
import json,re
from lift import quantities,run

def compile_frame(prompt,ground,program,symbol):
    ports=quantities(prompt)
    if not ground['agreed'] or len(ports)!=4:return
    known,asked=ground['slots']['known'],ground['slots']['missing']
    pair=[ground['first']['known_quantity'],ground['first']['missing_quantity']]
    item_tokens=[re.findall(r"[A-Za-z]+",q.casefold()) for q in pair]
    unique=[set(item_tokens[i])-set(item_tokens[1-i]) for i in (0,1)]
    if any(len(t)!=1 for t in unique):return
    labels=[next(iter(t)) for t in unique]
    taglets=[];qslots={}
    for i,(word,labelport) in enumerate(zip(labels,(known,asked))):
        hits=list(re.finditer(r'\b'+re.escape(word)+r'\b',prompt,re.I))
        countpos=prompt.index(pair[i]);span=(countpos,countpos+len(pair[i]))
        numeric=[m for m in hits if span[0]<=m.start()<span[1]];external=[m for m in hits if m not in numeric]
        if len(numeric)!=1 or len(external)!=1:return
        taglets.extend([(numeric[0].start(),numeric[0].end(),f'item{labelport}'),(external[0].start(),external[0].end(),f'price_item{i}')])
        qslots[labelport]=i
    for i,p in enumerate(ports):taglets.append((p['start'],p['end'],f'n{i}'))
    # Source names can exchange roles only when their cross-referenced price
    # and quantity use the same complete nominal head/scope.
    literals=[];types=[];end=0
    for l,r,name in sorted(taglets):
        if l<end:return
        literals.append(prompt[end:l]);types.append(name);end=r
    literals.append(prompt[end:])
    return dict(literals=literals,types=types,labels=labels,known=known,asked=asked,program=program.hex(),symbol=symbol)


def match_fields(frame,prompt):
    if not isinstance(prompt,str) or not 20<=len(prompt)<=850:return
    reg=''
    permitted='|'.join(map(re.escape,frame['labels']))
    for block,field in zip(frame['literals'],frame['types']):
        reg+=re.sub(r"(?<![A-Za-z])(?:an|a)(?![A-Za-z])",r"(?:a|an)",re.escape(block))
        if field.startswith('n'):
            reg+=r'(?P<'+field+r'>\d{1,9}(?:\.\d{1,2})?)'
        else:reg+='(?P<'+field+'>'+permitted+')'
    m=re.fullmatch(reg+re.escape(frame['literals'][-1]),prompt,re.I)
    if not m:return
    return m


def interpret(frame,prompt):
    goal_text=None
    m=match_fields(frame,prompt)
    if m is None and frame.get("goals"):
        for mark in re.finditer(r"[.!?]\s+",prompt):
            query=prompt[mark.end():].strip().casefold()
            for goal in frame["goals"]:
                pattern=re.escape(goal.casefold()).replace("lantern",r"(?P<item>[a-z]+) "+re.escape(frame["head"]))
                hit=re.fullmatch(pattern,query)
                if hit:
                    possible=match_fields(frame,prompt[:mark.end()]+frame["original_question"])
                    if possible and hit["item"]==possible["price_item1"].casefold():m=possible;break
            if m:break
    if m is None:return
    known,asked=frame['known'],frame['asked']
    named={m['item'+str(i)].casefold():Fraction(m['n'+str(i)]) for i in (known,asked)}
    if (len(named)!=2 or m['price_item0'].casefold()==m['price_item1'].casefold()
          or any(q.denominator!=1 or q<=0 for q in named.values())):return
    vals=[Fraction(m['n'+str(i)]) for i in range(4)]
    vals[known]=named[m['price_item0'].casefold()];vals[asked]=named[m['price_item1'].casefold()]
    if any(v<=0 for v in vals):return
    result=run(bytes.fromhex(frame["program"]),vals);cents=result*100
    if cents<0 or cents.denominator!=1:return
    return int(cents)
