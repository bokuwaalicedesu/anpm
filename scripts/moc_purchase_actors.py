"""Qualify optional buyer references using two independent name substitutions."""
from hashlib import sha256
import json,re
from moc_count_guard_language import call,obj,STRING
from moc_purchase_curriculum import _folder
from moc_receipt_observations import money
from moc_router_cycle import _save,_lock

def annotated(store,rows,limit=8):
    """Always recover cached qualifications. Limit only new native work."""
    root=_folder(store)/"buyer-references";root.mkdir(exist_ok=True,parents=True)
    result=[]
    probed=0
    for row in rows:
        if not row.get("qualified"):result.append(row);continue
        folder=root/row["source_id"];folder.mkdir(exist_ok=True)
        with _lock(folder/"buyer.lock"):
            dest=folder/"verified.json"
            if dest.exists():actors=json.loads(dest.read_bytes())
            elif probed<limit:
                actors=_probe(folder,row)
                probed+=1
                _save(dest,actors)
            else:
                actors=[]
        result.append({**row,"actors":actors} if actors else row)
    return result

def _probe(folder,row):
    q=row["prompt"]
    uid,x=call(folder,"identify","Identify the one explicitly named customer as the grammatical subject of a purchase or payment verb. "
        "Copy the complete exact subject including article or pronoun. If none exists or the sentence mentions more than one buyer, return NONE. "
        "Suggest two different proper names of people as hypothetical substitute purchasers, one first name for each. No item name can be a purchaser here.",
        q,obj({"subject":STRING,"replacement1":STRING,"replacement2":STRING}))
    name=x['subject'].strip();alternates=[v.strip() for v in (x['replacement1'],x['replacement2'])]
    if name.casefold()=="none" or not re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+){0,2}",name) or len(set(w.casefold() for w in [name,*alternates]))!=3:return []
    if not all(re.fullmatch(r"[A-Z][a-z]{1,18}",x) for x in alternates):return []
    spans=[m.span() for m in re.finditer(r"\b"+re.escape(name)+r"\b",q,re.I)]
    if not spans:return []
    protected=[(s["start"],s["end"]) for group in row["items"].values() for s in group.values()]
    if any(a<j and i<b for a,b in spans for i,j in protected):return []
    evidence=[uid]
    for idx,new in enumerate(alternates):
        txt=q
        for a,b in reversed(spans):txt=txt[:a]+new+txt[b:]
        rid,cents=money(folder,"counter"+str(idx),txt)
        if cents!=row["cents"]:return []
        evidence.append(rid)
    return [dict(start=a,end=b,text=q[a:b],kind="buyer",witnesses=evidence,alternates=alternates) for a,b in spans]
