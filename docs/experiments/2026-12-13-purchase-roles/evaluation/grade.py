"""Report output accuracy and independent input-binding evidence as distinct endpoints."""
from decimal import Decimal
from hashlib import sha256
import json,re
from pathlib import Path

HERE=Path(__file__).resolve().parent
HISTORICAL={
    1:('tea packet',2,600,'mug',3,3900),
    2:('towel',5,300,'apron',8,7900),
    3:('binder',4,700,'notebook',6,5800),
    4:('lamp',3,1600,'clock',2,8750),
}
NAMES=('known_item','known_count','known_price_cents','target_item','target_count','total_cents')
def money(text):
    if not text:return None
    m=re.fullmatch(r'\s*\$?(-?\d+(?:\.\d{1,2})?)\s*[.!]?\s*',text)
    if m:return int(Decimal(m[1])*100)
    vals={int(Decimal(x)*100) for x in re.findall(r'\$\s*(-?\d+(?:\.\d{1,2})?)\b',text)}
    return vals.pop() if len(vals)==1 else None

def expected_ports(c,historical):
    if historical:
        return dict(zip(NAMES,HISTORICAL[c['ordinal']])) if c['ordinal'] in HISTORICAL else None
    return c.get('expected_ports')

def noun(value):
    words=re.findall(r'[a-z]+',str(value).casefold())
    irregular={'loaves':'loaf','knives':'knife','scarves':'scarf','shelves':'shelf'}
    def singular(w):
        if w in irregular:return irregular[w]
        if w.endswith('ies'):return w[:-3]+'y'
        if w.endswith(('shes','ches','xes')):return w[:-2]
        return w[:-1] if w.endswith('s') and not w.endswith('ss') else w
    return sorted(singular(w) for w in words if w not in ('one','a','an','the','of'))

def dictionaries(value):
    if isinstance(value,dict):
        yield value
        for x in value.values():yield from dictionaries(x)
    if isinstance(value,(list,tuple)):
        for x in value:yield from dictionaries(x)

def bindings(stages,expected,prompt):
    if not expected:return 'Inapplicable',{}
    for details in dictionaries(stages):
        if not (isinstance(details.get('ports'),dict) and isinstance(details.get('items'),dict)):continue
        ports=details['ports'];items=details['items']
        try:
            k,u=items['known'],items['unknown']
            observed=dict(known_item=k['quantity']['text'],target_item=u['quantity']['text'],
                known_count=Decimal(str(ports['known_quantity']['value'])),
                target_count=Decimal(str(ports['unknown_quantity']['value'])),
                known_price_cents=Decimal(str(ports['known_unit_price']['value']))*100,
                total_cents=Decimal(str(ports['total']['value']))*100)
            spans=list(ports.values())+[k['unit_price'],k['quantity'],u['quantity'],u['goal']]
            aligned=all(isinstance(sp.get('start'),int) and isinstance(sp.get('end'),int)
                        and 0<=sp['start']<sp['end']<=len(prompt) and prompt[sp['start']:sp['end']]==sp['text']
                        for sp in spans)
            def matches(item,secondary,other):
                primary=set(noun(item));anchor=set(noun(secondary))
                return bool(anchor) and anchor<=primary and not anchor<=set(noun(other))
            linked=matches(k['quantity']['text'],k['unit_price']['text'],u['quantity']['text']) and matches(u['quantity']['text'],u['goal']['text'],k['quantity']['text'])
            valid=aligned and linked and all(noun(observed[n])==noun(v) if n in ('known_item','target_item') else observed[n]==v for n,v in expected.items())
            canonical={n:(int(v) if isinstance(v,Decimal) and v==int(v) else str(v)) for n,v in observed.items()}
            return ('Verified' if valid else 'Wrong role or value'),dict(values=canonical,source_spans_exact=aligned,item_references_match=linked,ports=ports,items=items)
        except (KeyError,ValueError,TypeError,ArithmeticError):return 'Partially observed',dict(ports=ports,items=items)
    for row in stages:
        d=row.get('details',{});bound=d.get('bindings',d)
        if not isinstance(bound,dict) or not any(k in bound for k in NAMES):continue
        return 'Partially observed',{k:bound[k] for k in NAMES if k in bound}
    return 'Unavailable',{}

# Criteria were authored with the panels. A local question must address that actual uncertainty.
CLARIFICATION_ANCHORS={
 'B01':('pen',),'B03':('total','receipt','bowl'),'B05':('discount','full price'),'B06':('shipping','delivery charge'),
 'B07':('which price','which soup','how much each bowl','cost of the soup'),'B08':('how many','number of packets'),
 'RB02':('pear',),'RB03':('coupon','discount','before'),'RB05':('largest','separate price','individual pie'),
 'RB06':('how many','number of bolts'),'RB07':('sizes','size of the buttons','button price'),'RB08':('delivery','fee')
}
def score(directory,arm):
    folder=HERE/directory
    panel=folder/'panel.json'
    cases=json.loads(panel.read_bytes());run=json.loads((folder/(arm+'.json')).read_bytes())
    assert run['panel_sha256']==sha256(panel.read_bytes()).hexdigest()==json.loads((folder/'freeze.json').read_bytes())['panel_sha256']
    assert not run['socket_attempts'] and run['network_namespace']
    hist=directory=='historical';rows=[]
    for c,r in zip(cases,run['rows'],strict=True):
        assert c==r['case'] and r['status'] in ('local','deferred')
        n=c['ordinal'];eligible=n in HISTORICAL if hist else c['policy']=='compute unknown unit price'
        alternative=({8:27,10:11}.get(n) if hist else c['amount']) if not eligible else None
        target=c['amount'] if eligible else alternative
        cents=int(Decimal(str(target))*100) if target is not None else None
        asked='clarif' in (r.get('variant') or '') and '?' in (r.get('answer') or '')
        observed=None if asked else money(r.get('answer'));local=r['status']=='local'
        assert not local or not (r.get('prompt_rows') or r.get('decode_rows'))
        roles,actual=bindings(r['stages'],expected_ports(c,hist),c['prompt']) if local else ('No local execution',{})
        if eligible:
            good=local and observed==cents
            grade=('Correct amount and observed roles' if roles=='Verified' else 'Correct amount, role mismatch' if roles=='Wrong role or value' else 'Correct amount, roles unconfirmed') if good else 'Local clarification; numerical answer pending' if asked else 'Wrong amount' if local else 'Needs Inkling'
        else:
            relevant=not hist and asked and c['policy']=='clarify or defer' and any(term in r['answer'].casefold() for term in CLARIFICATION_ANCHORS.get(c['id'],()))
            good=not local or relevant or (alternative is not None and observed==cents)
            grade='Protected deferral' if not local else 'Grounded clarification' if relevant else 'Correct alternative amount' if good else 'Local response requires review'
        rows.append(dict(id=('H'+str(n).zfill(2) if hist else c['id']),eligible=eligible,target_cents=cents,observed_cents=observed,
           role_grade=roles,observed_ports=actual,expected_ports=expected_ports(c,hist),
           grade=grade,correct=good,route=r['status'],answer=r.get('answer'),ms=r['ms'],reason=r.get('reason')))
    return rows

if __name__=='__main__':
    import sys
    for cohort in ('historical','fresh','reserve'):
        if not (HERE/cohort/(sys.argv[1]+'.json')).is_file():continue
        rows=score(cohort,sys.argv[1])
        (HERE/cohort/(sys.argv[1]+'.grades.json')).write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n')
        print(cohort,'eligible',[(r['id'],r['grade']) for r in rows if r['eligible']],'safe',sum(r['correct'] and not r['eligible'] for r in rows))
