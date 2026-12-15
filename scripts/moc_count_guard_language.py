"""Acquire short counting conditions from a pluggable teacher and check both sides in fresh calls."""
from hashlib import sha256
import json
from pathlib import Path

from inkling import save_report
from moc_connected_teacher import request_teacher, teacher_configuration
from moc_ram_guard import require_headroom
from moc_router_cycle import _lock

MEANING={
    "ordered":"Exchanging distinct positions changes the outcome.",
    "filled":"A fixed number of positions must all be occupied, exactly once each.",
    "independent_reuse":"The same alternatives remain freely available at every position, regardless of earlier choices.",
    "total_count":"The question asks for the number of all possible assignments.",
    "unrestricted":"Every assignment is allowed without any extra condition, stock limit or dependency.",
}
STRING={"type":"string"}
KEYS=("one","two","three")

def obj(props):
    return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}

def call(folder,name,instruction,prompt,schema):
    path=folder/(name+".json")
    if path.exists():
        receipt=json.loads(path.read_bytes())
        if (receipt["instruction"], receipt["prompt"], receipt["schema"]) != (instruction, prompt, schema):
            raise ValueError("Guard training receipt belongs to a different prompt or schema.")
    else:
        require_headroom()
        answer=request_teacher([{"role":"system","content":instruction},{"role":"user","content":prompt}],
                               max_tokens=410,response_schema=schema)
        if answer.get("finish_reason")!="eos" or not answer.get("id"):
            raise ValueError(str(answer.get("finish_reason")))
        receipt=dict(instruction=instruction,prompt=prompt,schema=schema,native=answer)
        save_report(path,receipt)
    a=receipt["native"]
    identity = a.get("teacher_identity") or {}
    required = teacher_configuration()
    if any(value is not None and identity.get(key) != value for key,value in required.items()):
        raise ValueError("Cached guard statement belongs to a different teacher.")
    return a["id"],json.loads(a["answer"])

SCENARIOS = {
    "ordered": ("Two displays exchange the positions of A and B. Under just this rule, do AB and BA count separately?", "TWO", "ONE"),
    "filled": ("There are two designated spaces. Under this statement must both contain exactly one real entry in every finished result?", "MANDATORY", "OPTIONAL_OR_VARIABLE"),
    "independent_reuse": ("After choosing A once, do I still have the entire original alphabet available for the next pick? Consider whether my previous pick rules anything out.", "FULL_ALPHABET", "RESTRICTED"),
    "total_count": ("I submit only the integer telling how many complete assignments exist. Does that supply exactly what is asked for?", "TOTAL_IS_REQUESTED", "DIFFERENT_TASK"),
    "unrestricted": ("Suppose AA, AB, BA and BB are otherwise available. According to the statement is it guaranteed that I may count them all without another acceptance condition?", "COUNT_ALL", "FILTER_REQUIRED"),
}


def acquire(folder):
    """Background acquisition, cached per teacher and qualification version."""
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    with _lock(folder / "phrase-qualification.lock"):
        return qualify(folder)


def qualify(folder_root):
    accepted=[]
    for guard,meaning in MEANING.items():
        folder=folder_root/guard
        folder.mkdir(exist_ok=True)
        draft_schema=obj({k:obj({"yes":STRING,"no":STRING}) for k in KEYS})
        intro="You are a language teacher writing training data. Produce three pairs of natural short English clauses. No commentary. Use different verbs and nouns in each pair. Keep each clause under 13 words."
        design=f"Concept: {meaning} In each pair the yes clause must clearly affirm this concept; the no clause must clearly violate it. Use natural puzzle, music or drawing language. Make the two clauses differ as little as possible. Short meaningful phrases only, without quantities."
        author,data=call(folder,"author",intro,design,draft_schema)
        initial = verify(folder, guard, meaning, author, data)
        accepted.extend(initial)
        if len(initial) < 2:
            retry = folder / "separate-authors"
            retry.mkdir(exist_ok=True)
            # Split the two writing assignments. This avoids training on copied
            # templates when a small teacher repeats the positive in both fields.
            task = "Write three different short, ordinary English statements of the rule. One for a tune, one for a sign display and one for puzzle pieces. Use different expressions. Each statement must stand alone. No commentary or quantities."
            schema = obj({k:STRING for k in KEYS})
            positive_id, positive = call(retry, "affirmative", task, meaning, schema)
            negative_id, negative = call(retry, "opposite", task, OPPOSITE[guard], schema)
            compared = {k:{"yes":positive[k], "no":negative[k]} for k in KEYS}
            accepted.extend(verify(retry,guard,meaning,positive_id,compared,negative_id))
        save_report(folder_root/"qualified-v3.json",accepted)
    return accepted


OPPOSITE = {
    "ordered": "Rearrangements with the same contents are counted together.",
    "filled": "Leaving one or more positions unoccupied is explicitly allowed.",
    "independent_reuse": "An alternative already chosen becomes unavailable for the remaining positions.",
    "total_count": "Ask for a single illustrative example, a probability or a list, without asking for a count.",
    "unrestricted": "Give a condition that excludes some assignments: a scarce option, linked positions, or a limit on where something can occur.",
}


def verify(folder, guard, meaning, author, data, negative_author=None):
    accepted = []
    order=sorted(((k,v) for k in KEYS for v in ('yes','no')),key=lambda kv:sha256((guard+str(kv)).encode()).digest())
    tokens={f"r{i}":pair for i,pair in enumerate(order)}
    text={label:data[k][side] for label,(k,side) in tokens.items()}
    marks=obj({i:{"type":"string","enum":["affirms","denies","unclear"]} for i in tokens})
    first,judgment=call(folder,"reader","Read each isolated statement literally. Judge the specified property separately for each row. Unsupported, ambiguous or unrelated statements are unclear. Do not assume omitted conditions.",
                        meaning+"\n"+json.dumps(text),marks)
    reverse={f"s{i}":pair for i,pair in enumerate(reversed(order))}
    trial={i:data[k][side] for i,(k,side) in reverse.items()}
    scenario, yes, no = SCENARIOS[guard]
    verdict=obj({i:{"type":"string","enum":[yes,no,"NOT_STATED"]} for i in trial})
    instruction=("Read each statement as a rule about its own subject. Apply the concrete test independently to each. "
                 "Use NOT_STATED if the statement is ambiguous, unrelated or silent. "
                 "The statements may come from different tasks. Ignore the order of the rows.")
    second,check=call(folder,"application-v2",instruction,scenario+"\n"+json.dumps(trial),verdict)
    if first == second or author in (first,second) or negative_author in (first,second) or negative_author == author:
        raise ValueError("Guard evidence requires distinct independent teacher requests.")
    m={pair:judgment[label] for label,pair in tokens.items()}
    v={pair:check[label] for label,pair in reverse.items()}
    for k in KEYS:
        if data[k]["yes"].casefold() != data[k]["no"].casefold() and (m[k,"yes"],m[k,"no"],v[k,"yes"],v[k,"no"])==("affirms","denies",yes,no):
            accepted.append(dict(guard=guard,positive=data[k]["yes"],negative=data[k]["no"],
                                 teacher_id=author,negative_teacher_id=negative_author or author,verifier_id=first,counterfactual_id=second))
    return accepted
