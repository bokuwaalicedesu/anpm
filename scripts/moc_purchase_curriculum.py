"""Background-only acquisition of grounded examples for missing-price lessons."""
from fractions import Fraction
from hashlib import sha256
import json
import re
from moc_connected_teacher import request_teacher, teacher_configuration
from moc_context_links import contract_id
from moc_ram_guard import require_headroom
from moc_router_cycle import _lock, _save
from moc_receipt_observations import money

VERSION = "purchase-role-natural-curriculum.v2"
ORIGINAL = dict(known_quantity=4, unknown_quantity=2, known_unit_price=5, total=44)
CHANGED = dict(known_quantity=6, unknown_quantity=3, known_unit_price=4, total=81)
PAIRS = (("plate","cup"),("pen","ruler"),("bag","shirt"),("lamp","clock"),("book","folder"),("bowl","vase"))
# These specify which facts belong together. Inkling writes every sentence.
DESIGNS = (
    (("total","known_quantity","unknown_quantity"),("known_unit_price",),("goal",)),
    (("known_quantity","unknown_quantity"),("total",),("known_unit_price",),("goal",)),
    (("known_quantity","known_unit_price"),("unknown_quantity",),("total",),("goal",)),
    (("total",),("unknown_quantity","known_quantity"),("known_unit_price",),("goal",)),
    (("unknown_quantity","known_quantity","known_unit_price"),("total",),("goal",)),
    (("unknown_quantity",),("known_quantity","known_unit_price"),("total",),("goal",)),
    (("total","unknown_quantity","known_quantity"),("known_unit_price",),("goal",)),
    (("known_quantity",),("unknown_quantity",),("known_unit_price",),("total",),("goal",)),
)
VOICES=("a buyer asking a friend in their own words", "a teacher writing a very short math problem",
        "a cashier talking to a customer","a shopper double-checking a receipt","a supply clerk at work",
        "someone comparing two ordinary purchases")
def _folder(store):
    return store.path/"purchase-role-evidence"/VERSION/contract_id(teacher_configuration())

def _write(root,index):
    file=root/f"{index:02d}-writer.json"
    plan=DESIGNS[index%len(DESIGNS)]
    k,u=PAIRS[(index+index//8)%len(PAIRS)]
    if index%3==1:k,u=u,k
    system=("You write natural elementary arithmetic word problems. Return ONLY the problem itself in English. "
            "Use short natural sentences with exactly one final question. No solution, title, instructions or commentary.")
    values={"total":"$44","known_quantity":f"4 {k}s","unknown_quantity":f"2 {u}s","known_unit_price":f"$5 per {k}","goal":f"price of a single {u}"}
    user=("Turn this data into a realistic small purchase question written by "+VOICES[(index+index//8)%len(VOICES)]+
          ". Keep dollar signs, digits and the item names. No fees. You can choose your own wording. "
          "Sentence grouping, in order:\n"+"\n".join(" + ".join(values[x] for x in g) for g in plan))
    if file.exists():
        receipt=json.loads(file.read_bytes())
        if (receipt["system"],receipt["user"])!=(system,user):raise ValueError("Changed authoring prompt")
        response=receipt["native"]
    else:
        require_headroom()
        response=request_teacher([dict(role="system",content=system),dict(role="user",content=user)],max_tokens=1400)
        _save(file,dict(system=system,user=user,native=response))
    if response.get("finish_reason")!="eos" or response.get('teacher_identity')!=teacher_configuration():return None
    return response['id'],k,u," ".join(response['answer'].split())

def _span(text,a,b):return dict(start=a,end=b,text=text[a:b])

def _ground(written,index, *, allow_imperative=False):
    if not written:return None
    author,k,u,text=written
    if not 25 < len(text) < 600 or not (text.endswith("?") and text.count("?")==1 or
            allow_imperative and text.endswith(".") and "?" not in text):return None
    bounds=[]
    for m in re.finditer(r'(?:[.!?](?=\s|$))',text):
        start=bounds[-1][1] if bounds else 0
        while start<len(text) and text[start].isspace():start+=1
        bounds.append((start,m.end()))
    if not 1<=len(bounds)<=7 or bounds[-1][1]!=len(text):return None
    nums=list(re.finditer(r'(?<![A-Za-z0-9.])\$?\d+(?:\.\d{1,2})?(?![A-Za-z0-9])',text))
    if len(nums)!=4:return None
    ports={};clauses={};items={"known":{},"unknown":{}}
    for role,value in ORIGINAL.items():
        cash=role in ("known_unit_price","total")
        hit=[m for m in nums if m[0].startswith('$')==cash and Fraction(m[0].lstrip('$'))==value]
        if len(hit)!=1:return None
        a,b=hit[0].span()
        ports[role]={**_span(text,a,b),"value":str(value) if cash else value}
        hs=[(l,h) for l,h in bounds if l<=a<b<=h]
        if len(hs)!=1:return None
        clauses[role]=_span(text,*hs[0])
    clauses['goal']=_span(text,*bounds[-1])
    names={x:[m.span() for m in re.finditer(r'\b'+x+r's?\b',text,re.I)] for x in (k,u)}
    for role,item,alias in (("known_quantity","known","quantity"),("unknown_quantity","unknown","quantity"),
                ("known_unit_price","known","unit_price"),("goal","unknown","goal")):
        segment=clauses[role];mentions=[(a,b) for a,b in names[k if item=="known" else u] if segment["start"]<=a<b<=segment["end"]]
        if not mentions:return None
        if len(mentions)>1:
            number=ports.get(role)
            if number is None:
                qty=items[item].get("quantity")
                other=[m for m in mentions if qty and m!=(qty["start"],qty["end"])]
                if len(other)!=1:return None
                mentions=other
            else:
                mentions.sort(key=lambda p:min(abs(p[0]-number['end']),abs(p[1]-number['start'])))
        items[item][alias]=_span(text,*mentions[0])
    # A row with another unbound mention cannot silently change the owner.
    if any(set(v)-{(s["start"],s["end"]) for s in items[label].values()} for v,label in ((names[k],"known"),(names[u],"unknown"))):
        return None
    return dict(prompt=text,qualified=False,source_id=sha256(text.encode()).hexdigest(),teacher_id=author,
                teacher_identity=teacher_configuration(),ports=ports,items=items,clauses=clauses,
                goal="unknown_unit_price",scope="two_line_no_adjustments",evidence=[author],checks=[],
                cents=1200,source_kind="Inkling-authored purchase with controlled item identities and ground-truth world",design=index)

def _change(row,world):
    text=row['prompt']
    for role,s in sorted(row['ports'].items(),key=lambda x:-x[1]['start']):
        new=('$' if role in ('total','known_unit_price') else '')+str(world[role])
        text=text[:s['start']]+new+text[s['end']:]
    return text

def _verify(root,row):
    from moc_count_guard_language import call,obj
    # The worked-answer grader is instructed to find a unit price. A separate
    # reader must first establish that this is what the text itself requests.
    schema=obj({"request":{"type":"string","enum":["unit price of one identified item","something else or unclear"]},
                "given":{"type":"string","enum":["unit price of a single item","price of a whole group or unclear"]},
                "total":{"type":"string","enum":["whole cost of exactly the two given lines","different basis or unclear"]}})
    question=row["prompt"]
    tid,sem=call(root,f"{row['design']:02d}-scope","Read literally. Label the actual requested deliverable, given price and total. Any additional goal, unknown charge, discount, or bundle ambiguity is a different basis or an unclear request.",question,schema)
    row["scope_labels"]=sem;row['evidence'].append(tid)
    row["qualified"]=False
    if sem!={"request":"unit price of one identified item","given":"unit price of a single item","total":"whole cost of exactly the two given lines"}:return False
    for name,world in (("observed",ORIGINAL),("altered",CHANGED),("exchanged",dict(CHANGED,known_quantity=3,unknown_quantity=6))):
        q=_change(row,world)
        expected=100*Fraction(world["total"]-world["known_quantity"]*world["known_unit_price"],world["unknown_quantity"])
        tid,cents=money(root,f"{row['design']:02d}-{name}",q)
        row["evidence"].append(tid);row["checks"].append(dict(kind=name,teacher_id=tid,cents=cents,expected_cents=int(expected),prompt=q))
        if cents!=expected:return False
    row["qualified"]=True
    return True

def acquire(store,limit=24):
    """Background cycle; the bounded curriculum and its native evidence are durable."""
    root=_folder(store);root.mkdir(parents=True,exist_ok=True)
    rows=[]
    for i in range(limit):
        p=root/f"{i:02d}-qualification.json"
        with _lock(root/f"{i:02d}.lock"):
            if p.exists():v=json.loads(p.read_bytes())
            else:
                draft=_write(root,i)
                row=_ground(draft,i)
                passed=row is not None and _verify(root,row)
                v=dict(index=i,decision="qualified" if passed else "withheld",lesson=row,
                       reason="Complete source, role and price checks" if passed else "Incomplete spans or failed source/counterfactual check")
                _save(p,v)
            if v["decision"]=="qualified":rows.append(v['lesson'])
    return rows

def _example(row,k,u):
    """Change the goods and amounts of a source whose referents were already certified."""
    changes={}
    for role,span in row["ports"].items():
        key=(span["start"],span["end"])
        # Some native annotations exclude the currency symbol from its span.
        changes[key]=("$" if "$" in span["text"] else "")+str(ORIGINAL[role])
    for label,noun in (("known",k),("unknown",u)):
        for use,s in row['items'][label].items():
            word=noun+"s" if use=="quantity" or s["text"].strip().lower().endswith("s") else noun
            key=(s["start"],s["end"])
            if key not in changes:changes[key]=word
    result=row["prompt"]
    for (a,b),w in sorted(changes.items(),reverse=True):result=result[:a]+w+result[b:]
    return result

def paraphrases(store,rows,per_source=5):
    """Use a validated purchase as weak supervision for new surface proposals."""
    root=_folder(store)/"native-rewrites";root.mkdir(parents=True,exist_ok=True)
    instructions=("Ask it in casual first-person English, using different verbs.",
                  "Describe the goods in a different order, as a very short third-person word problem.",
                  "Make the quantities and total a single natural statement and ask a short final question.",
                  "Start with the known price or the total charge. Make the question easy to read.",
                  "Give a terse everyday version. Use different phrasing for the single-item rate and the question.")
    accepted=[]
    for row in rows:
        if not row.get('qualified') or not row.get('source_id'):continue
        folder=root/row["source_id"];folder.mkdir(exist_ok=True)
        with _lock(folder/"rewrite.lock"):
            for i,instruction in enumerate(instructions[:per_source]):
                path=folder/f"rewrite-{i}.json"
                if path.exists():vote=json.loads(path.read_bytes())
                else:
                    k,u=PAIRS[(int(row["source_id"][:4],16)+i)%len(PAIRS)]
                    seed=_example(row,k,u)
                    system=("You rewrite a real arithmetic question for a human reader. Return only the new question, as complete natural English sentences. Do not solve it, comment or add another question. Preserve the purchasing facts, dollar signs, item names, and all four numeric quantities. Use digits for the quantities.")
                    task=instruction+"\n\n"+seed
                    rp=folder/f"writer-{i}.json"
                    if rp.is_file():native=json.loads(rp.read_bytes())["native"]
                    else:
                        require_headroom()
                        native=request_teacher([dict(role="system",content=system),dict(role="user",content=task)],max_tokens=1350)
                        _save(rp,dict(system=system,user=task,native=native))
                    text=" ".join(native.get("answer","").split()).strip('" ')
                    one=_ground((native.get("id"),k,u,text),i) if native.get('finish_reason')=='eos' and native.get('teacher_identity')==teacher_configuration() else None
                    if one:one.update(source_kind="Inkling paraphrase of verified source",parent_source=row['source_id'])
                    good=one and _verify(folder,one)
                    vote=dict(decision="qualified" if good else "withheld",lesson=one,seed=seed,reason="Teacher interventions passed" if good else "Source or counterfactual withholding")
                    _save(path,vote)
                if vote['decision']=='qualified':accepted.append(vote['lesson'])
    return accepted

def training_rows(store, seed_rows):
    """Grow language coverage in the background from source-qualified transactions."""
    from moc_purchase_actors import annotated
    from moc_purchase_utterances import prepare
    from moc_purchase_variation import vary
    seed = sorted((r for r in seed_rows if r.get("qualified")), key=lambda r: r["source_id"])
    if not seed:
        return []
    by_source = {r["source_id"]: r for r in annotated(store, seed)}
    # Keep every acquired source and past rewrite. Once the initial bank
    # covers eight independent seeds, new misses teach relationships directly.
    # A partially written rewrite directory remains resumable after restart.
    root = _folder(store) / "native-rewrites"
    expanded = [r for r in seed if (root / r["source_id"]).is_dir()]
    novel = [r for r in seed if not (root / r["source_id"]).is_dir()]
    parents = expanded + novel[:max(0, 8 - len(expanded))]
    for stream in (acquire(store), prepare(store), paraphrases(store, parents), vary(store)):
        for row in stream:
            by_source.setdefault(row["source_id"], row)
    return list(by_source.values())
