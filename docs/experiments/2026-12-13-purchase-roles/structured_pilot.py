"""Acquire sentence-level receipt roles from the connected teacher's own examples."""
from hashlib import sha256
from pathlib import Path
from fractions import Fraction
import json
import re

from moc_connected_teacher import teacher_configuration
from moc_count_guard_language import call, obj, STRING
from moc_context_links import contract_id
from moc_router_cycle import _lock, _save

VERSION = "purchase-role-curriculum.v1"
ROLES = ("known_quantity","unknown_quantity","known_unit_price","total","goal")
DESIGNS = (
    (("total","known_quantity","unknown_quantity"),("known_unit_price",),("goal",)),
    (("known_quantity","unknown_quantity"),("total",),("known_unit_price",),("goal",)),
    (("known_quantity","known_unit_price"),("unknown_quantity",),("total",),("goal",)),
    (("total",),("unknown_quantity","known_quantity"),("known_unit_price",),("goal",)),
    (("known_quantity","unknown_quantity","known_unit_price"),("total",),("goal",)),
    (("unknown_quantity",),("known_quantity","known_unit_price"),("total",),("goal",)),
    (("total","unknown_quantity","known_quantity"),("goal",),("known_unit_price",)),
    (("total",),("known_quantity",),("unknown_quantity",),("known_unit_price",),("goal",)),
)
STYLES=("a shopper asking a friend, brisk conversational English", "a concise school word problem, third person",
        "a shopkeeper speaking about a customer, ordinary plain prose","a customer describing their bill from a market",
        "a short purchase report in writing", "a natural question to a calculator app")
PAIRS=(("plate","cup"),("pen","ruler"),("scarf","shirt"),("lamp","clock"),("book","folder"),("bowl","vase"))
ORIGINAL=dict(known_quantity=4,unknown_quantity=2,known_unit_price=5,total=44)
CHANGED=dict(known_quantity=6,unknown_quantity=3,known_unit_price=4,total=81)
WORD=r"(?<![a-z])[a-z]+(?![a-z])"

def _spelling(w):
    return (w,w[:-1]+"ves" if w.endswith("rf") else w+"s",w+"s")

def _span(text,start,end):
    return {"start":start,"end":end,"text":text[start:end]}

def _spec(known,unknown):
    return {"known_quantity":f"the purchase included 4 {known}s",
            "unknown_quantity":f"the purchase included 2 {unknown}s",
            "known_unit_price":f"the price PER SINGLE {known} is $5",
            "total":"the final combined cost of these two lines is $44",
            "goal":f"ask the reader for the price of just ONE {unknown}"}

def _author(folder,index,attempt):
    groups=DESIGNS[index%len(DESIGNS)]
    known,unknown=PAIRS[(index+index//len(DESIGNS))%len(PAIRS)]
    if index%3==1:known,unknown=unknown,known
    facts=_spec(known,unknown)
    style=STYLES[(index//len(DESIGNS)+index)%len(STYLES)]
    fields={chr(97+i):", ".join(facts[k] for k in group) for i,group in enumerate(groups)}
    system=("Write a short natural English two-item purchase question. Each output field is ONE grammatical sentence with just the supplied facts. "
        "Preserve the item nouns (regular singular/plural), quantity digits 4 and 2 and exact currency forms $5 and $44. "
        "Include each required noun once per field where feasible. Make explicit that the given price buys ONE item. "
        "In a field with both number-of-items and unit price you can mention the same item only once. "
        "The text alone must determine the requested price. Do not solve, add conditions or include another purchase.")
    prompt=style+"\n"+json.dumps(fields)
    if attempt:prompt+="\nPlease restate with ordinary simple wording. Use the bare item nouns rather than pronouns."
    tid,parts=call(folder,f"{index:02d}-author-{attempt}",system,prompt,obj(dict.fromkeys(fields,STRING)))
    return tid,groups,known,unknown,[parts[k].strip() for k in fields]

def _ground(index,author,groups,known,unknown,parts):
    text=" ".join(parts)
    if not 15<len(text)<=600 or not text.strip():return None
    ports={};clauses={};items={"known":{},"unknown":{}}
    at=0
    for group,part in zip(groups,parts,strict=True):
        if not part or any(ch in part for ch in "\n{}[]"):return None
        spans={}
        for name,entity in (("known",known),("unknown",unknown)):
            tokens=set(_spelling(entity))
            spans[name]=[(at+m.start(),at+m.end()) for m in re.finditer(WORD,part,re.I) if m[0].lower() in tokens]
        for role in group:
            clauses[role]=_span(text,at,at+len(part))
            if role!="goal":
                num=ORIGINAL[role]
                money=role in ("total","known_unit_price")
                rx=(r"\$" if money else r"(?<!\$)") + r"(?<![\d.])"+str(num)+r"(?:\.00)?(?!\d)"
                matches=list(re.finditer(rx,part))
                if len(matches)!=1:return None
                m=matches[0];s=_span(text,at+m.start(),at+m.end())
                s["value"]=str(num) if money else num
                ports[role]=s
            if role=="total":continue
            ent="known" if role in ("known_quantity","known_unit_price") else "unknown"
            kind="quantity" if role.endswith("_quantity") else "goal" if role=="goal" else "unit_price"
            mentions=spans[ent]
            if not mentions:return None
            if len(mentions)>1:
                # Identical repeated names are disambiguated by the closest aligned
                # number in the teacher's sentence; complete sources are rechecked later.
                n=ports.get(role)
                if n is None:return None
                mentions=sorted(mentions,key=lambda m:min(abs(m[0]-n["end"]),abs(n["start"]-m[1])))
            items[ent][kind]=_span(text,*mentions[0])
        at+=len(part)+1
    if set(ports)!=set(ORIGINAL):return None
    return dict(prompt=text,qualified=True,source_id=sha256(text.encode()).hexdigest(),teacher_id=author,
                teacher_identity=teacher_configuration(),ports=ports,items=items,clauses=clauses,
                goal="unknown_unit_price",scope="two_line_no_adjustments",evidence=[author],checks=[],cents=1200,
                source_kind="connected teacher invented a receipt from independently supplied line roles",design=index)

def _change(row,world):
    text=row["prompt"]
    for role,s in sorted(row["ports"].items(),key=lambda p:-p[1]["start"]):
        token=("$" if "$" in s["text"] else "")+str(world[role])
        text=text[:s["start"]]+token+text[s["end"]:]
    return text

def _label(folder,name,question):
    from moc_receipt_observations import money
    return money(folder,name,question)

def _verify(folder,row):
    for name,world in (("original",ORIGINAL),("novel",CHANGED),("exchange",dict(CHANGED,known_quantity=3,unknown_quantity=6))):
        q=_change(row,world)
        want=100*Fraction(world["total"]-world["known_quantity"]*world["known_unit_price"],world["unknown_quantity"])
        tid,cents=_label(folder,f'{row["design"]:02d}-{name}-{row["source_id"][:12]}',q)
        row["evidence"].append(tid)
        row["checks"].append(dict(kind=name,teacher_id=tid,cents=cents,expected_cents=int(want),prompt=q))
        if cents!=want:return False
    return True

def acquire(store, limit=24):
    """Background only. Keep rejected proposals with their evidence on SSD."""
    root=store.path/"purchase-role-evidence"/VERSION/contract_id(teacher_configuration())
    root.mkdir(exist_ok=True,parents=True)
    with _lock(root/"author.lock"):
        accepted=[]
        for i in range(limit):
            path=root/f"{i:02d}-review.json"
            if path.exists():
                review=json.loads(path.read_bytes())
            else:
                review={"index":i,"decision":"withheld","attempts":[]}
                for attempt in (0,1):
                    a,groups,k,u,parts=_author(root,i,attempt)
                    row=_ground(i,a,groups,k,u,parts)
                    if row and _verify(root,row):
                        review.update(decision="qualified",lesson=row);break
                    review["attempts"].append({"author":a,"reason":"Unusable spans or failed numerical intervention","lesson":row})
                _save(path,review)
            if review["decision"]=="qualified":accepted.append(review["lesson"])
        return accepted
