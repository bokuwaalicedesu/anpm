"""Prove item-role transfer and individual-price request forms on independently priced goods."""
from fractions import Fraction
from pathlib import Path
import re
from moc_count_guard_language import call,obj,STRING
from moc_receipt_ports import interpret
from moc_receipt_observations import money
from moc_receipt_algebra import rebind


def qualify_frame(folder,source,frame,slots):
    k,u,p,t=slots
    endings=re.split(r"(?<=[.!?])\s+",source)
    if len(endings)<2:return
    query=endings[-1]
    # The same concrete unit noun must follow each price reference in the
    # source. A mere occurrence of the item elsewhere does not ground it.
    pos=[frame['types'].index('price_item'+str(i)) for i in (0,1)]
    heads=[re.match(r'\s+([a-z]+)\b',frame['literals'][i+1],re.I) for i in pos]
    if not all(heads) or heads[0][1].lower()!=heads[1][1].lower():return
    head=heads[0][1].lower();frame.update(head=head,original_question=query,goals=[])
    test=folder/'goal-native';test.mkdir(exist_ok=True)
    brief='Write three different short natural questions, each asking the price of one lantern. Use the word lantern once in each question; no other merchandise or prices. One question in each string.'
    uid,forms=call(test,'author',brief,'Imagine you are buying something but want to know its individual price. Provide three wordings.',obj({'first':STRING,'second':STRING,'third':STRING}))
    ids=[uid]
    initial=[None]*4
    for j,n in zip(slots,[12,8,"4.25",113]):initial[j]=n
    changed=rebind(source,initial)
    source_body=changed[:-len(query)]
    for name,form in forms.items():
        if len(form)>90 or len(re.findall(r'\blantern\b',form,re.I))!=1 or not form.endswith('?'):continue
        options=[form]
        if 'one lantern' in form:options.append(form.replace('one lantern','each lantern'))
        for candidate in options:
            passed=True
            for ix,(label,expected) in enumerate(((frame['labels'][1],775),(frame['labels'][0],425))):
                target=re.sub(r'\blantern\b',label+' '+head,candidate,flags=re.I)
                full=source_body+target
                from hashlib import sha256
                rid,value=money(test,'goal-'+sha256(full.encode()).hexdigest()[:18],full)
                ids.append(rid);passed=passed and value==expected
            if passed:frame["goals"].append(candidate)
        if len(frame['goals'])>=2:break
    if not frame["goals"]:return
    values=[None]*4
    for j,n in zip(slots,[12,8,"4.25","112.12"]):values[j]=str(n)
    def prompt(group_swap=False,price_swap=False):
        labels=frame['labels'];args={'n'+str(i):v for i,v in enumerate(values)}
        args.update({'item'+str(k):labels[int(group_swap)],'item'+str(u):labels[int(not group_swap)],
                     'price_item0':labels[int(price_swap)],'price_item1':labels[int(not price_swap)]})
        if group_swap:args['n'+str(k)],args['n'+str(u)]=args['n'+str(u)],args['n'+str(k)]
        return ''.join(t+args[n] for t,n in zip(frame['literals'],frame['types']))+frame['literals'][-1]
    for tag,q,expect in [('unequal-groups',prompt(group_swap=True),764),('unequal-prices',prompt(price_swap=True),651)]:
        rid,v=money(test,tag,q);ids.append(rid)
        if v!=expect or interpret(frame,q)!=expect:return
    # Must preserve all other conditions and only serve the requested item.
    correct=source_body+frame['goals'][0].replace('lantern',frame['labels'][1]+' '+head)
    known=source_body+frame['goals'][0].replace('lantern',frame['labels'][0]+' '+head)
    invalids=[known,'Including a discount, '+changed,changed.rstrip('?')+' after fees?',
              changed.replace(frame['labels'][1],frame['labels'][0]),
              changed.replace('4.25','unknown'),rebind(source,[str(v) if i!=u else '0' for i,v in enumerate(initial)])]
    if interpret(frame,correct)!=775 or any(interpret(frame,q) is not None for q in invalids):return
    return frame,ids
