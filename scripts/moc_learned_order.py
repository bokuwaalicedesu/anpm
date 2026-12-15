"""Induce a selective order classifier from labeled observations of two economic adjustments."""
from collections import Counter, defaultdict
from fractions import Fraction
from functools import lru_cache
import hashlib
from itertools import permutations
import json
from pathlib import Path
import re
from time import perf_counter_ns

import ctypes as C
from moc_curriculum import write_durable
from moc_money_learning import cents, scalar_answer, contract
from moc_money_composition import evaluate, serve_binding, _ORIG_EVALUATE
from moc_native_retail import lib as _retail_lib, raise_retail, take_json, to_json_bytes

SCHEMA = "anpm.order-model.v1"
ROUTER_FILE = Path("routers/money-order-v1.json")
NUMBER = r"\d+(?:\.\d+)?"
TOKEN = re.compile(
    rf"(?:\$\s*|\busd\s*)({NUMBER})(?!\w)|\b({NUMBER})\s*(?:dollars?|usd)\b"
    rf"|\b({NUMBER})\s*(?:%|per\s*cent\b)|([a-z]+)|({NUMBER})|([^\w\s])", re.I)
FEE = {"fee","surcharge","charge"}
DISCOUNT = {"discount","markdown","rebate","reduction","off"}
UNSUPPORTED = re.compile(
    r"\b(?:tax(?:es)?|vat|tip|cashback|coupon|shipping tax|refund|round(?:ed|ing)?|eur|euros?|gbp|pounds?|"
    r"if|unless|either|whether|or|unclear|unspecified|unknown|possibly|ambiguous|depends|maybe|"
    r"twice|double|multiple|reverse|ignore|instead|without|never|not|both orders|any order|no order|"
    r"which order|whichever|regardless|cheaper|cheapest|highest|lowest|compare|uncertain|undecided|"
    r"explain|explanation|itemi[sz]e|breakdown|write|email|invoice number|code|calculate the difference)\b", re.I)
# The feature vocabulary defines what evidence may be considered. It contains no direction labels.
# This deliberately excludes ordinary action verbs, noun identity and the order of mention on its own.
CUES = set("before after then next first second last finally afterwards afterward subsequently once prior "
           "following followed precede precedes preceding start begin finish initially later earlier "
           "subsequent lastly beforehand ultimately finalise finalize".split())
MORPH = {"afterward":"afterwards","lastly":"last","preceding":"precede","precedes":"precede",
         "initially":"first","finally":"last"}
# This conservative domain vocabulary checks which work was requested. It contains
# no answer to the question of which adjustment goes first.
DOMAIN_WORDS = set("""
a an the this that my your our its it i me we you us their they to on in of at so as
is are was be being been by and with from for into onto out once just only now
up how much what s do does would should could can will shall have has get gets
give tell find want like need use using calculate compute show quote total final
ending resulting new full amount balance price starting initial original base
cost costs costing purchase order cart bill billing checkout pay paid paying
owe owes owed spend money usd dollar dollars per cent percentage percent fixed
flat handling service processing fee fees charge charges surcharge discount discounts
deduction reduction markdown rebate off cut add adds added adding include includes
included including apply applies applied applying take takes taking taken deduct
deducts deducting deducted subtract subtracting subtracted remove removing removed
charge charging charged discounted discounting subtracts adjust adjustment
adjustments operations both complete exactly work current subtotal result answer
those these each them get this sequence step steps please figure tell after
doing out finish finished finishing until done right start begin follows followed
go goes comes last comes first assessed assessing assess billed original rates
usdnum pctnum very sum put puts
""".split()) | CUES
GLUE = DOMAIN_WORDS - {"until","doing"}
NEGATIVE_SCOPE = re.compile(r"\b(?:even if|only if|"
                            r"ignore|not|rather than|original price only|except|without|undetermined|"
                            r"no particular|wrap|compose|email|show (?:your|the) (?:work|steps))\b")
NAMES = {"flat_fee":"fixed fee","discount":"discount"}
SCOPED = re.compile(r"\b(?:but|instead|except|however|whereas)\b")


def checkpoint_path(store):
    return Path(store.path) / ROUTER_FILE


@lru_cache(maxsize=12)
def _load(path, inode, size, modified):
    out = C.c_void_p()
    rc = _retail_lib().anpm_order_checkpoint_load(str(path.parent.parent).encode("utf-8"), C.byref(out))
    if rc != 1:
        raise_retail(ValueError)
    return take_json(out)


def load_model(store):
    target = checkpoint_path(store)
    try:
        st = target.stat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    return _load(target, st.st_ino, st.st_size, st.st_mtime_ns)


def analyze(prompt):
    """Bind observed USD/percentage quantities independently from their requested temporal order."""
    s = prompt.lower().replace("’","'").replace("‐","-")
    t, cash, rates, bad = [],[],[],False
    for match in TOKEN.finditer(s):
        prefix, suffix, pct, word, bare, punct = match.groups()
        if prefix or suffix:
            cash.append((len(t),prefix or suffix))
            t.append("usdnum")
        elif pct:
            rates.append((len(t),pct))
            t.append("pctnum")
        else:
            t.append(word or bare or punct)
            bad |= bool(bare)
    fees = [i for i,w in enumerate(t) if w in FEE]
    discs = [i for i,w in enumerate(t) if w in DISCOUNT]
    if not fees or not (rates or discs):
        return None
    err = {"reason":"Two distinct USD amounts and one percentage are required to bind both pathways."}
    if len(cash)!=2 or len(rates)!=1 or bad or any(len(v)>12 for _,v in cash+rates):
        return err
    if any(i and t[i-1] in ("-","−") for i,_ in cash+rates) or Fraction(rates[0][1])>100:
        return {"reason":"The amounts or discount lie outside the admitted nonnegative price contract."}
    if UNSUPPORTED.search(s) or SCOPED.search(s):
        return {"reason":"An unresolved condition, alternative, ambiguity or additional task prevents safe composition."}
    def fee_distance(i):
        # Prefer the immediate noun phrase; crossing a clause boundary is weak evidence.
        return min(abs(j-i)+6*sum(t[k] in ".,;!?" for k in range(min(i,j)+1,max(i,j))) for j in fees)
    distances = [fee_distance(i) for i,_ in cash]
    if distances[0]==distances[1] or min(distances)>6:
        return {"reason":"Cannot distinguish the fee amount from the initial balance."}
    fi = distances.index(min(distances))
    base_index, base = cash[1-fi]
    # Unknown residual requests must not be silently dropped when known work is present.
    if NEGATIVE_SCOPE.search(s) or any(w.isalpha() and w not in DOMAIN_WORDS for w in t[base_index+1:]) or any(w in {"%", "$"} for w in t):
        return {"reason":"The complete request or reference of an ordering cue falls outside the admitted price scope."}
    args = {"flat_fee":cash[fi][1],"discount":rates[0][1]}
    # A reference to an action may appear after its operands were introduced in an earlier sentence.
    markers = {i:"flat_fee" for i in fees}
    markers.update({i:"discount" for i in discs+[rates[0][0]]})
    sentence = 0
    groups=[]
    for i,w in enumerate(t):
        if w in ".?!":
            sentence=i+1
        if i in markers:
            kind=markers[i]
            repeated = bool(groups and set(t[groups[-1][2]+1:i]) & (CUES | {"and","again"}))
            if groups and groups[-1][0]==kind and groups[-1][3]==sentence and not repeated:
                groups[-1][2]=i
            else:
                groups.append([kind,i,i,sentence])
    # If both actions are stated twice, select an independently complete order-bearing sentence.
    if len(groups)>2:
        spans=[]
        for start in sorted({g[3] for g in groups}):
            local=[g for g in groups if g[3]==start]
            end=next((i for i in range(start,len(t)) if t[i] in ".?!"),len(t))
            if len(local)==2 and local[0][0]!=local[1][0] and set(t[start:end]) & CUES:
                spans.append((local,start,end))
        if len(spans)!=1:
            return {"reason":"The action references do not identify one complete ordering clause."}
        local,lo,hi=spans[0]
        # Earlier clauses may introduce values. Further action instructions cannot disappear.
        if any(g[3]>hi for g in groups):
            return {"reason":"Another action was requested after the identified ordering clause."}
        groups=local
    else:
        lo = groups[0][3] if groups else 0
        hi = next((i for i in range(groups[-1][2]+1,len(t)) if t[i] in ".?!"),len(t)) if groups else 0
    if len(groups)!=2 or groups[0][0]==groups[1][0]:
        return {"reason":"Could not locate both distinct action references."}
    a,b=groups
    features=[]
    for i in range(lo,hi):
        word=t[i]
        if word not in CUES:
            continue
        # eg 'before A, B' and 'A before B' need distinct feature coordinates.
        region="prefix" if i<a[1] else "suffix" if i>b[2] else "between"
        # A marker modifying the starting price or an unrelated actor is not evidence
        # about these actions. Both adjacent action spans must cover the cue.
        if region=="prefix" and base_index>=lo and i<=base_index<a[1]:
            continue
        left,right = (i,a[1]) if region=="prefix" else (b[2],i) if region=="suffix" else (a[2],b[1])
        if any(w.isalpha() and w not in GLUE for w in t[left+1:right]):
            continue
        lemma=MORPH.get(word,word)
        features.append(region+":"+lemma)
    return {"base":base,"arguments":args,"mention_order":[a[0],b[0]],"features":sorted(set(features))}


def bind_order(prompt, model):
    obs=analyze(prompt)
    if obs is None:
        return None
    decision={"method":"teacher-learned relational feature votes","model":model.get("version") if model else None}
    if obs.get("reason"):
        return {**obs,"order_decision":decision}
    decision.update(obs)
    orientations = list(permutations(obs["mention_order"]))
    choices=[{"order":list(x),"selected":False} for x in orientations]
    votes = {f:model["features"][f] for f in obs["features"] if model and f in model["features"]}
    decision["votes"]=votes
    active={v["direction"] for v in votes.values()}
    if model is None:
        reason="The order router has no trained checkpoint."
    elif not votes:
        reason="No independently supported learned cue licenses an order."
    elif len(active)!=1:
        reason="The observed ordering cues disagree."
    else:
        reverse=next(iter(active))=="reverse"
        order=orientations[int(reverse)]
        choices[int(reverse)]["selected"]=True
        return {"base":obs["base"],"actions":[(op,obs["arguments"][op]) for op in order],
                "order_decision":decision,"plan_candidates":choices}
    return {"reason":reason,"plan_candidates":choices,"order_decision":decision}


def serve(store, prompt):
    if (evaluate is _ORIG_EVALUATE and hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        out = C.c_void_p()
        rc = _retail_lib().anpm_learned_order_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), C.byref(out))
        if rc == 0:
            return None
        if rc == 1:
            return take_json(out)
        raise_retail(ValueError)
    start=perf_counter_ns()
    model=load_model(store)
    binding=bind_order(prompt,model)
    if binding is None:
        return None
    result=serve_binding(store,binding,start)
    result["order_decision"]=binding["order_decision"]
    return result


def amounts(store, operands):
    actual={}
    for seq in permutations(("flat_fee","discount")):
        amount=Fraction(operands["base"])
        for op in seq:
            node=store.lookup_execution(contract(op))
            if not node:
                raise ValueError(f"Teach the existing {op} equation before qualifying order labels.")
            amount,_,_=evaluate(node["graph"],amount,Fraction(operands[op]),"training")
        actual[seq]=cents(amount)
    return actual


def label_observation(teacher, obs, expected_totals):
    if teacher["finish_reason"]!="eos":
        return "rejected", "Truncated teacher response"
    if teacher["answer"].strip().upper().rstrip(".")=="CLARIFY":
        return "abstain", "Inkling requested clarification"
    try:
        answer=scalar_answer(teacher["answer"])
    except ValueError as exc:
        return "rejected",str(exc)
    orders=[k for k,v in expected_totals.items() if v==answer]
    if len(orders)!=1:
        return "rejected", "Teacher total failed to distinguish exactly one stored path order"
    if not obs or "mention_order" not in obs:
        return "rejected", "The role binder could not locate both arguments reliably"
    return ("forward" if list(orders[0])==obs["mention_order"] else "reverse"),"Unique match to executed paths"


def fit(rows):
    # A cue is promoted only after two matching observations covering BOTH operation-mention orders.
    req = {"rows": list(rows), "include_counts": True}
    out = C.c_void_p()
    rc = _retail_lib().anpm_learned_order_train(to_json_bytes(req), C.byref(out))
    if rc != 1:
        raise_retail(ValueError)
    model = take_json(out)
    return model["features"], model.get("feature_counts", {})


def fit_and_publish(store, receipts, output, manifest_sha, guard):
    cases=[]
    for receipt in receipts:
        guard.check()
        lesson,r=receipt["lesson"],receipt["response"]
        obs=analyze(lesson["prompt"]) or {}
        totals=amounts(store,lesson["operands"])
        label,reason=label_observation(r,obs,totals)
        if obs.get("arguments") and (obs["base"]!=lesson["operands"]["base"] or
                any(obs["arguments"][k]!=lesson["operands"][k] for k in NAMES)):
            raise ValueError("Bound argument differs from the curriculum's supplied numeric values")
        cases.append({"id":lesson["id"],"prompt":lesson["prompt"],"answer":r["answer"],"elapsed_ms":r["elapsed_ms"],
                      "positions":r["positions"],"teacher_request_id":r["id"],"key":receipt["key"],
                      "features":obs.get("features",[]),"mention_order":obs.get("mention_order",[]),
                      "label":label,"label_reason":reason,"candidate_totals":{"/".join(k):v for k,v in totals.items()}})
    features,counts=fit(cases)
    if not features or {v["direction"] for v in features.values()}!={"forward","reverse"}:
        raise ValueError("The teacher supplied insufficient contrastive examples for both directions.")
    version=hashlib.sha256(json.dumps(features,sort_keys=True).encode()).hexdigest()
    model={"schema":SCHEMA,"version":version,"training_sha256":manifest_sha,"features":features}
    active=checkpoint_path(store)
    guard.check()
    write_durable(output/"router.json",model)
    from moc_order_checkpoint import install, owned_bytes
    from moc_learning_events import before_commit, committed
    before_commit(store.path)
    changed = install(active,model)
    if changed:
        committed(store.path, "Order router updated", active)
    loaded_bytes = owned_bytes(load_model(store))
    return {"active_checkpoint_updated":changed,"router_object_bytes":loaded_bytes,"schema":"anpm.order-training.v1","training":{"source":"Numeric Inkling totals matched to both admitted executions",
             "examples":len(cases),"accepted_labels":sum(r["label"] in ("forward","reverse") for r in cases),
             "abstained_labels":sum(r["label"]=="abstain" for r in cases),"rejected":sum(r["label"]=="rejected" for r in cases),
             "teacher_positions":sum(r["positions"] for r in cases),"learned_features":len(features)},
            "checkpoint":str(active),"model_bytes":active.stat().st_size,"version":version,"feature_counts":counts,"lessons":cases}
