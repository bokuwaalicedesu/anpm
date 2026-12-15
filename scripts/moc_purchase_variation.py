"""Grow purchase construction diversity with independently checked Inkling rewrites."""
import json

from moc_connected_teacher import teacher_configuration, request_teacher
from moc_ram_guard import require_headroom
from moc_count_guard_language import call, obj, STRING
from moc_context_links import contract_id
from moc_purchase_curriculum import _ground, _verify
from moc_router_cycle import _save, _lock

POLICY = "purchase-predicate-variation.v1"
SUBJECTS = (
    "A named person is the grammatical subject.",
    "The two types of goods are the grammatical subject. No buyer name.",
    "The purchase document is the grammatical subject.",
    "A business is the grammatical subject. Give it a short name.",
    "The speaker reports their own shopping.",
    "Start with the total money and then describe what it paid for.",
)
GOALS = (
    "Finish with a direct question.",
    "Finish with a short instruction in the imperative, ending in a period.",
    "Use a conversational question in the last sentence.",
)
GOODS = (("book", "hat"), ("mug", "pen"), ("button", "plate"), ("trivet", "saucer"))


def vary(store):
    root = store.path / "purchase-role-evidence" / POLICY / contract_id(teacher_configuration())
    root.mkdir(exist_ok=True, parents=True)
    accepted = []
    for index in range(len(SUBJECTS) * len(GOALS)):
        folder = root / str(index)
        folder.mkdir(exist_ok=True)
        with _lock(folder / "variant.lock"):
            result = folder / "qualification.json"
            if result.exists():
                decision = json.loads(result.read_bytes())
            else:
                known, other = GOODS[index % len(GOODS)]
                prompt = (f"Write an everyday purchase problem for a person to solve. Use the actual item names and digits: "
                          f"the entire purchase of 4 {known}s and 2 {other}s cost $44. The unit price of a {known} was $5. "
                          f"The customer needs the unit price of a {other}. No other goods, costs or tasks. "
                          f"{SUBJECTS[index % len(SUBJECTS)]} {GOALS[index // len(SUBJECTS)]}")
                instruction = ("Write the actual three short sentences as they would appear on the page. "
                               "The first states the entire transaction, the second tells the known unit price, "
                               "the last requests the other unit price. Mention the second product by name in the request. "
                               "Choose your own English vocabulary. Do not write about writing a problem or describe a style. "
                               "Use each numeric figure once, dollar signs on money, and no calculations.")
                rid, fields = call(folder, "author", instruction, prompt,
                                   obj(dict.fromkeys(("purchase", "price", "goal"), STRING)))
                text = " ".join(fields[k].strip() for k in ("purchase", "price", "goal"))
                row = _ground((rid, known, other, text), index, allow_imperative=True)
                if row:
                    row["source_kind"] = "Native subject and question construction"
                verified = bool(row and _verify(folder, row))
                decision = dict(decision="qualified" if verified else "withheld", lesson=row, text=text)
                _save(result, decision)
            if decision["decision"] == "withheld" and decision.get("lesson") is None:
                decision = repair(folder, index, decision)
            if decision["decision"] == "qualified":
                accepted.append(decision["lesson"])
    return accepted


def repair(folder, index, draft):
    """Give the teacher back a malformed structured draft and obtain plain prose."""
    out = folder / "repair-qualification.json"
    if out.exists():
        return json.loads(out.read_bytes())
    known, other = GOODS[index % len(GOODS)]
    instruction = ("Repair this incomplete arithmetic question for a human reader. "
                   "Return only the complete revised word problem, with no answer or commentary. "
                   "The figures and ownership must be understandable from reading your prose alone.")
    request = (f"The previous draft was: {draft['text']}\n"
               f"Facts: total $44; 4 {known}s, 2 {other}s; $5 per {known}; wanted price of one {other}. "
               "Mention the known price in a complete sentence that names its item. "
               "Use short sentences, digit quantities and dollar signs. "
               + SUBJECTS[index % len(SUBJECTS)] + " " + GOALS[index // len(SUBJECTS)])
    raw = folder / "repair-writer.json"
    if raw.exists():
        receipt = json.loads(raw.read_bytes())
        if (receipt["system"],receipt["user"]) != (instruction,request):
            raise ValueError("Repair evidence belongs to a different request")
        answer = receipt["native"]
    else:
        require_headroom()
        answer = request_teacher([dict(role="system",content=instruction),dict(role="user",content=request)],max_tokens=1200)
        _save(raw,dict(system=instruction,user=request,native=answer))
    text = " ".join(answer["answer"].split()).strip('" ')
    row = None
    if answer.get("finish_reason")=="eos" and answer.get("teacher_identity")==teacher_configuration():
        row = _ground((answer["id"],known,other,text),index,allow_imperative=True)
    if row:
        row["source_kind"] = "Native repair of an incomplete predicate proposal"
    dest=folder/"repaired"
    dest.mkdir(exist_ok=True)
    valid=bool(row and _verify(dest,row))
    result=dict(decision="qualified" if valid else "withheld", lesson=row,text=text)
    _save(out,result)
    return result
