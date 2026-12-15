"""Independent typed perturbations of durable lessons, with an exact Decimal oracle."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from itertools import combinations
import json
from moc_admission import ram_admission_store
from moc_purchase_roles import compile_model,Reader

HERE=Path(__file__).resolve().parent
STUDY=HERE.parent

def replace(text,fields):
    changes=[]
    for span,value in fields:
        a,b=span["start"],span["end"]
        if value is None:raise ValueError("Missing substitution.")
        changes.append((a,b,str(value)))
    if len(set((a,b) for a,b,v in changes))!=len(changes):raise ValueError("An item mention overlaps a changed port.")
    for a,b,v in sorted(changes,reverse=True):text=text[:a]+v+text[b:]
    return text

def oracle(k,u,p,total):
    if not u or not k:return None
    value=(Decimal(total)-Decimal(k)*Decimal(p))/Decimal(u)
    x=value*100
    return int(x) if value>=0 and x==x.to_integral_exact() else None

def cases(rows):
    out=[]
    for r in rows:
        q=r['prompt'];ports=r['ports'];names=r['items']
        def amounts(k,u,p,total):
            def fmt(n,num):
                return str(num) if "$" not in ports[n]['text'] else "$"+str(num)
            return [(ports[n],fmt(n,num)) for n,num in (('known_quantity',k),('unknown_quantity',u),('known_unit_price',p),('total',total))]
        def case(tag,source,expected):out.append(dict(id=r['source_id'][:10]+'-'+tag,prompt=source,expected_cents=expected))
        for tag,(k,u,p,t) in {
            "tie-counts":(4,4,"3.50","42.00"),
            "count-direction-A":(2,5,"3.50","42.00"),
            "count-direction-B":(5,2,"3.50","42.00"),
            "equal-total-and-price":(2,5,"7.50","7.50"),
            "zero-unknown":(2,0,"3.50","42.00"),
            "zero-known":(0,5,"3.50","42.00"),
            "fractional-cent":(2,3,"5.25","13.00"),
            "negative-result":(3,2,"10.25","5.00"),
        }.items():case(tag,replace(q,amounts(k,u,p,t)),oracle(k,u,p,t))
        # Keep the physical number fields unchanged. Change only the names of
        # the priced line and the requested line. A reversed semantic binding
        # gives 12.25 instead of 7.00 on the independently chosen receipt.
        unit=names['known']['unit_price'];asked=names['unknown']['goal'];ki=names['known']['quantity']
        if unit['start']!=ki['start']:
            case("switch-tier",replace(q,amounts(2,5,"3.50","42.00")+[(unit,asked["text"]),(asked,unit["text"])]),1225)
        case("target-given",replace(q,[(asked,unit['text'])]),None)
        # A whole-bundle question may have a well-defined numerical answer.
        # It is outside this per-unit contract even if numerically coincident.
        for obs in r.get('checks',[]):
            if obs.get('label')=='bundle-opposite':case('teacher-bundle-opposite',obs['prompt'],None)
        case('additional-line',q+' The purchase also included a third item with an unknown price.',None)
        case('defer-ownership',q+' The seller is unsure which line had the quoted price.',None)
    return out

def signed():
    return [v for p in (STUDY/'acquisition').glob('*.json') if isinstance((v:=json.loads(p.read_bytes())),dict) and v.get('qualified') is True]

def main():
    import sys
    rows=signed()
    inputs=cases(rows)
    target=HERE/'frozen-mutations.json'
    if target.exists() and json.loads(target.read_bytes())!=inputs:raise ValueError('The preregistered mutation panel is fixed.')
    if not target.exists():target.write_text(json.dumps(inputs,indent=2)+'\n')
    if '--freeze' in sys.argv:
        print(len(inputs),sha256(target.read_bytes()).hexdigest());return
    store=ram_admission_store();model,errors=compile_model(store,rows);assert not errors,errors
    reader=Reader(model);outputs=[]
    for c in inputs:
        got=reader.read(c['prompt']);v=None if got is None else got[0]
        outputs.append(dict(**c,actual=v,correct=v==c['expected_cents']))
    out=dict(panel_sha256=sha256(target.read_bytes()).hexdigest(),count=len(outputs),correct=sum(c['correct'] for c in outputs),rows=outputs)
    (HERE/'mutation-results.json').write_text(json.dumps(out,indent=2)+'\n')
    print(out['correct'],out['count'])
    for c in outputs:
        if not c['correct']:print(c)
if __name__=='__main__':main()
