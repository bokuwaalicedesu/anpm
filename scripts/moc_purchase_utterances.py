"""Distil short typed purchase statements from Inkling and verify their composition."""
from hashlib import sha256
import json,re
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_router_cycle import _lock,_save
from moc_count_guard_language import call,obj,STRING
from moc_purchase_curriculum import _ground,_verify

VERSION="purchase-utterances.v1"
# Only the role composition is supplied. All surface realizations come from Inkling.
TYPES={
    "basket":("4 plates and 2 cups were bought. No other fact.",("known_quantity","unknown_quantity")),
    "total":("The bill for all the goods is $44. Use no item names or quantities.",("total",)),
    "unit":("A plate is priced at $5 for one unit. Use the item name exactly once. Do not mention cups.",("known_unit_price",)),
    "ask":("Ask for the price of one cup. Do not mention plates or any amounts. Use exactly one question mark.",("goal",)),
    "left":("The purchase includes 4 plates. Do not mention any other fact.",("known_quantity",)),
    "right":("The purchase includes 2 cups. Do not mention any other fact.",("unknown_quantity",)),
    "line":("4 plates were bought at $5 apiece. Say the item name only once and the fact that $5 is a unit price.",("known_quantity","known_unit_price")),
    "paid":("Two types of goods were bought together for $44: 4 plates and 2 cups. State only these facts, without changing the numbers. No other amount.",("total","known_quantity","unknown_quantity")),
}
LAYOUTS=(("basket","unit","total","ask"),("paid","unit","ask"),("total","basket","unit","ask"),
         ("line","right","total","ask"),("total","left","unit","right","ask"),("right","line","total","ask"))
REGISTERS=("a customer speaking informally in the first person","a short ordinary school arithmetic problem in the third person")
def folder(store):
    return store.path/'purchase-role-evidence'/VERSION/contract_id(teacher_configuration())

def phrases(root,kind,voice):
    ids=("a","b","c","d","e","f")
    notion,slots=TYPES[kind]
    mode="questions" if kind=="ask" else "statements"
    system=f"Write six short natural English {mode} that each independently express exactly the same supplied fact. Vary grammar, order and vocabulary. Each must be one complete sentence that could appear verbatim in a shopping problem, with sentence punctuation. Respond with the six sentences only, each in its own required field."
    prompt=f"Voice: {REGISTERS[voice]}. Fact: {notion} Keep digits and dollar signs whenever a numeral is supplied."
    pid,raw=call(root,f"{kind}-phrases-{voice}",system,prompt,obj(dict.fromkeys(ids,STRING)))
    out=[]
    for s in raw.values():
        s=s.strip().strip('"').strip()
        if not 8<=len(s)<=145 or s in {v[0] for v in out}:continue
        if mode=="questions" and (s.count("?")!=1 or not s.endswith("?")):continue
        if mode=="statements" and ("?" in s or not s.endswith(".")):continue
        if sum(1 for _ in re.finditer(r"[.!?](?=\s|$)",s))!=1:continue
        if set(re.findall(r"\$?\d+(?:\.\d+)?",s))!=set({"known_quantity":"4","unknown_quantity":"2","total":"$44","known_unit_price":"$5"}[r] for r in slots if r!="goal"):continue
        out.append((s,pid))
    return sorted(out)

def _pick(rows,seed):
    return rows[int(sha256(seed.encode()).hexdigest()[:12],16)%len(rows)]

def prepare(store,limit=36):
    root=folder(store);root.mkdir(exist_ok=True,parents=True)
    with _lock(root/"compose.lock"):
        pools={}
        for kind in TYPES:
            options=[]
            for v in range(len(REGISTERS)):options.extend(phrases(root,kind,v))
            pools[kind]=list(dict.fromkeys(options))
        _save(root/"inventory.json",pools)
        accepted=[]
        for i in range(limit):
            p=root/f"receipt-{i:02d}.json"
            if p.exists():trial=json.loads(p.read_bytes())
            else:
                shape=LAYOUTS[i%len(LAYOUTS)]
                if any(not pools[k] for k in shape):continue
                selections=[_pick(pools[k],f"{i}/{k}") for k in shape]
                text=" ".join(c[0] for c in selections)
                witnesses=list(dict.fromkeys(c[1] for c in selections))
                row=_ground((witnesses[0],"plate","cup",text),100+i)
                if row:
                    row.update(source_kind="Composition of native-authored complete purchase assertions",phrase_ids=witnesses)
                    row['evidence']=witnesses.copy()
                passed=bool(row and _verify(root,row))
                trial=dict(decision="qualified" if passed else "withheld",lesson=row,text=text)
                _save(p,trial)
            if trial['decision']=="qualified":accepted.append(trial['lesson'])
        return accepted
