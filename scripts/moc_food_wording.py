"""Teacher-validated wording families for bounded food-to-organ explanations."""
from hashlib import sha256
import re

from moc_router_unanswered import completion_issue
from moc_teaching_loop import claim_status, record_trial, freeze_challenge

# These words define the input language; a teacher verdict cannot suppress uncovered qualifiers.
COMMON = set("""a an the after inside across along as at by for from in into of on through during to with go goes
and happens happen how why which what where does do is are it its their them these they
our we i you your body bodies people person typical normally can could would please
explain describe outline trace follow tell show outline follow walk me us through link connect relate path route
food foods meal eat eating eaten consume consumed consumption ingested ingestion
some someone somebody ones an ordinary normally typically generally includes included comes come becomes in the part parts place site structure connection between
nutrient nutrients dietary found present provides provide supplied supplies
my about once when first then occurs leads plays role this that involved involved's
bowl serving slice glass piece cup plain cooked contains containing example""".split())
DIGEST=set("""starch starchy carbohydrate carbohydrates digestion digestive digest digested digestible digesting
break breaks broken breaking breakdown down split splits converted converts turn turns product products
sugar sugars glucose simple resulting released end ends up uptake absorb absorbs absorbed absorbing
absorption taken take moves enter enters reach reaches bloodstream blood lining gut intestine
intestinal small organ organs system tract mostly mainly start starts next resulting process processed ultimately digestion pathway nutrients produced generated step steps
absorbed body's bloodstream's mouth enzyme enzymes activity chewed chew""".split())
BONE=set("""calcium mineral minerals mineralization mineralisation mineralized mineralised mineralizing
mineralising chemical chemistry compound form forms composed composition component incorporated incorporated incorporation become becomes
bone bones skeletal skeleton tissue tissues health healthy hard hardness strong strength strength's
support supports supported supporting benefit benefits beneficial contributes contribute contributing helps help helping
builds build building maintain maintains maintaining maintenance formation material gives
gives structural structure deposited used uses normal hardening addition body's grow growth""".split())
LABELS = ("DIGESTION","BONE","QUANTITY","REVERSED","OTHER")
DOMAIN = "food_wording"
VERSION = "source-to-site-en-v1"
SITES = {"DIGESTION":"small intestine","BONE":"bones"}
BASIS = "typed-educational-roles/" + VERSION


def bind(prompt, foods):
    if not isinstance(prompt,str) or len(prompt)>400 or re.search(r"[^A-Za-z\s,?.'’-]",prompt):
        return None
    text=prompt.casefold().replace("’","'").replace("yoghurt","yogurt")
    text=re.sub(r"\bpotato\b","potatoes",text)
    words=re.findall(r"[a-z]+(?:'[a-z]+)?",text)
    vocab=set(words)
    found=vocab.intersection(foods)
    if len(found)!=1 or not vocab.intersection({"which","what","where","how","explain","describe","trace","connect","follow","show","why","tell","walk","outline"}):
        return None
    name=found.pop()
    # A first-person habitual meal is valid; clinical requests, quantities, conditions,
    # negation, alternatives and extra predicates have no slots in this family.
    if "my" in vocab and "body" not in vocab:
        return None
    if len(re.findall(r"[?]",text.rstrip(" ?. ")))>0:
        return None
    if vocab <= COMMON | DIGEST | {name} and vocab & {"starch","starchy","carbohydrate","carbohydrates","sugar","sugars","glucose"}:
        if not vocab.intersection({"absorbed","absorbs","absorb","absorbing","absorption","uptake"}):
            return None
        # A meal or its nutrient supplies the input; the food cannot be an absorber.
        if (re.search(r"\b"+name+r"\s+(?:can\s+|does\s+)?absorb",text)
                or re.search(r"\b(?:into|to|through|by) (?:the )?"+name+r"\b",text)
                or re.search(r"\b(?:starch|sugars?|glucose|carbohydrates?)\s+(?:(?:can|does|do|themselves)\s+)?absorb(?:s)?\b",text)
                or re.search(r"\b(?:small intestine|gut)\b.*\b(?:provide|produce|supply)",text)):
            return None
        label="DIGESTION"
    elif vocab <= COMMON | BONE | {name} and vocab & {"bone","bones","skeletal","skeleton"}:
        if not vocab & {"calcium","mineral","minerals","nutrient","nutrients"} or not vocab & {
            "support","supports","help","helps","benefit","benefits","beneficial","contributes","contribute","maintain","maintains","build",
            "building","formation","mineralization","mineralisation","structure","structural","connect","link","hardness"}:
            return None
        # Check the direction even if the same three nouns appear in a reverse assertion.
        if (re.search(r"\b(?:bones?|skeleton)\b(?: \w+){0,2} (?:suppl\w*|provid\w*|build\w*|form\w*|produc\w*|contain\w*|support(?:s)?|strengthen\w*|maintain\w*|giv\w*)\b.*\b"+name+r"\b",text)
                or re.search(r"\b(?:in|from|into) (?:the )?bones?\b.*\b"+name+r"\b",text)
                or re.search(r"\b(?:into|to) (?:the )?"+name+r"\b",text)):
            return None
        label="BONE"
    else:
        return None
    # Multiple requested outputs are outside this single-path family, apart from
    # the paired digestion goal (breakdown plus its absorption site).
    extra = re.findall(r"\band\s+(?:(?:then|also)\s+)*(what|which|who|where|when|how|why|explain|describe|tell|show|trace|outline)\b", text)
    if extra and not (label == "DIGESTION" and len(extra) == 1 and
                      re.search(r"\band\s+(?:(?:then|also)\s+)*(?:where\b|which organ\b)[^?!.]*\babsorb\w*\b",text)):
        return None
    return label, ((name,), SITES[label], vocab)


def _question(prompt):
    return ("Classify the requested RESULT. Read the entire question. "
            "QUANTITY means the user asks for a number or quantity (for example, grams), regardless of topic. "
            "REVERSED means the organ makes the food or the food absorbs from the organ. "
            "DIGESTION means explaining dietary starch breakdown and where humans absorb the sugars. "
            "BONE means explaining how dietary calcium supports bone structure. "
            "OTHER means any different purpose, clinical claim or additional goal. "
            "First decide whether the requested answer is a number. Then check the direction.\nQuestion: " + prompt +
            "\nWhich result is requested? Choose QUANTITY, REVERSED, DIGESTION, BONE, or OTHER.")


def status(store,label):
    return claim_status(store,DOMAIN,VERSION+"/"+label,BASIS)


def teach(prompt,label,paths,store,reference,run,stage,admission,call,budget,on_event):
    from moc_food_science import _choice, _matches, _check_ram, _edges, paths_for, FOODS
    name=paths[0][0]["start"]
    original=paths[0]
    choices=[r["start"] for r in _edges(store,0)
             if r["end"]==original[0]["end"] and r["start"]!=name]
    if not choices:
        return False
    other=sorted(choices)[0]
    relation=VERSION+"/"+label
    if status(store,label)["generalization"]=="quarantined":
        return False
    source=sha256((VERSION+"\0"+label+"\0"+other+"\0"+prompt).encode()).hexdigest()
    swapped=re.sub(r"\b"+re.escape(name)+r"\b",other,prompt,flags=re.I)
    if swapped==prompt:
        # Normalized international spellings or singular potato still need a real changed example.
        swapped=re.sub(r"\b(?:yoghurt|potato)\b",other,prompt,flags=re.I)
    new_binding=bind(swapped,FOODS)
    new_path=paths_for(store,new_binding[1]) if new_binding and new_binding[0]==label else []
    if swapped==prompt or len(new_path)!=1 or new_path[0][0]["start"]!=other:
        return False
    _check_ram(10)
    primary=call(prompt,reference,general_text=True,on_event=on_event,max_tokens=min(1300,budget or 1300))
    run.update(route=primary["route"],answer=primary["answer"],native=primary,variant="food_wording",skill="food_science",
               prompt_rows=primary["prompt_rows"],decode_rows=primary["decode_rows"])
    if completion_issue(primary):
        admission("withheld","Teacher did not finish the example","abstain")
        return True
    observed=[primary]
    def classify(text):
        reply=_choice(call,_question(text),LABELS,reference)
        observed.append(reply)
        if (completion_issue(reply) or reply["teacher_provider"]!=primary["teacher_provider"]
                or reply["teacher_adapter"]!=primary["teacher_adapter"]
                or len({r["id"] for r in observed})!=len(observed)):
            return "INVALID"
        return reply["answer"].strip()
    # Independently known destination and nutrient keep a classifier label from authorizing a new fact.
    ref_ok=(_matches(primary["answer"],original[0]["end"]) and
            (_matches(primary["answer"],original[-1]["end"])
             or (label=="BONE" and bool(re.search(r"skelet",primary["answer"],re.I)))))
    target=classify(prompt)
    neg="How many grams of "+original[0]["end"]+" in "+name+" will reach my "+("bones" if label=="BONE" else "blood")+"?"
    neg_result=classify(neg)
    evidence=dict(prompt=prompt,answer=primary["answer"],target_label=target,control_prompt=neg,
                  control_label=neg_result,proofs=[r["id"] for r in observed],
                  dependencies=[r["claim_id"] for r in original],
                  changed_dependencies=[r["claim_id"] for r in new_path[0]])
    local=record_trial(store,domain=DOMAIN,relation=relation,source_id=BASIS,teacher_id=primary["id"],
                       checks=dict(target=target==label and ref_ok,control=neg_result=="QUANTITY"),evidence=evidence)
    transfer=None
    if local["active"]:
        predicted=dict(label=label,food=other,endpoint=SITES[label])
        frozen=freeze_challenge(store,domain=DOMAIN,relation=relation,source_id=source,prediction=predicted)
        changed=classify(swapped)
        foil=("Do bones produce "+other+" from calcium?" if label=="BONE"
              else "Does "+other+" absorb sugar from the human intestine?")
        negative=classify(foil)
        evidence.update(prediction=predicted,changed_food_prompt=swapped,changed_label=changed,
                        wrong_direction=foil,wrong_direction_label=negative,proofs=[r["id"] for r in observed])
        transfer=record_trial(store,domain=DOMAIN,relation=relation,source_id=source,teacher_id=primary["id"],
                              challenge=frozen,checks=dict(target=changed==label,control=negative in ("REVERSED","OTHER")),evidence=evidence)
    run.update(prompt_rows=sum(r["prompt_rows"] for r in observed),decode_rows=sum(r["decode_rows"] for r in observed),
               food_wording=dict(label=label,local=local,transfer=transfer,evidence=evidence))
    passed=bool(transfer and transfer["scope"]=="promoted")
    admission("admitted" if passed else "withheld","Verify food question roles on changed food and scope controls",
              "ok" if passed else "abstain",label_kind=label,transfer=transfer,local=local)
    return True
