"""Learn finite lexical predicates under minimal semantic substitutions, unrelated to exam wording."""
from pathlib import Path
from hashlib import sha256
import json,re
from moc_count_guard_language import call,obj,STRING
from moc_count_scope import lemma
from moc_router_cycle import _save

FRAMES={
    "actor":("verbs describing actually assigning one value to each position (past, present or imperative)",
        "Mira {x} every holder with a piece.","We {x} every place with an entry.",
        "Does the sentence say the actor actually gives a value to every position? Pure possession, removal, discussion and optional action do not suffice.","inspects"),
    "indexed":("adjectives indicating that individual positions are explicitly distinguishable or ordered",
        "Each of the {x} holders receives a color.","The output records the choices for the {x} positions.",
        "Are the holders distinguishable specifically because of the inserted word, so swapping assignments between different holders can be told apart?","identical"),
    "output":("single English nouns for completed configurations, arrangements or designs someone can count",
        "Count the finished {x}.","How many different {x} can be constructed?",
        "Can the noun denote the entire constructed result rather than an elementary input, part, rate or measurement?","probabilities"),
    "stock":("nouns for the supply or stock of material available for selection",
        "The {x} of the pieces is unlimited.","The pieces' {x} is unlimited.",
        "Does the subject name the available quantity of pieces?","weight"),
    "unbounded":("adjectives indicating an effectively inexhaustible supply available to draw repeatedly",
        "The supply of each option is {x}.","The available stock of every pigment is {x}.",
        "Does the inserted word say that drawing any item will not deplete its availability?","limited")}
KEYS=tuple("t"+str(i) for i in range(12))
FLAG={"type":"boolean"}

def acquire(folder,rows):
    folder=Path(folder);folder.mkdir(exist_ok=True,parents=True);out={}
    for k,(terms,first,second,question,decoy) in FRAMES.items():
        rid,generated=call(folder,k+"-words","Suggest twelve DIFFERENT fitting single English words; put only one word per field.",
                           "Produce "+terms+".",obj({x:STRING for x in KEYS}))
        words={w.lower().strip() for w in generated.values() if re.fullmatch('[a-zA-Z]{2,16}',w)}
        # Surface vocabulary here comes from teacher-positive texts and their
        # grounded guard citations, independent of evaluation vocabulary.
        for row in rows:
            if not row["qualified"]:continue
            a=row["annotation"]
            if k=="output":words.update([row.get("names",{}).get("outcomes_noun","")])
            if k=="indexed":words.update(w.lower() for w in re.findall(r"\b[A-Za-z]+ed\b",a.get('ordered_evidence',''),re.I))
            if k=="actor":
                words.update(w.lower() for w in re.findall(r"\b([A-Za-z]+)\s+(?:each|every|all)\b",row["prompt"],re.I))
        words=sorted(w for w in words if re.fullmatch('[a-z]{2,16}',w) and w!=decoy)
        kept={}
        for batch in range(0,len(words),7):
            group=words[batch:batch+7]; survivors=set(group);ids=[rid]
            for j,frame in enumerate((first,second)):
                order=group[:] if j==0 else group[::-1]
                order.insert((batch+j)%len(order),decoy)
                items={f"case{i}":frame.format(x=w) for i,w in enumerate(order)}
                wid,resp=call(folder,k+f"-{batch}-{j}","Judge the meaning of each sentence. "+question,
                              json.dumps(items),obj({u:FLAG for u in items}));ids.append(wid)
                if resp[f"case{order.index(decoy)}"]:survivors.clear()
                survivors.intersection_update(w for i,w in enumerate(order) if resp[f"case{i}"])
            for w in survivors:kept[lemma(w)]=ids
        out[k]=kept
    _save(folder/'verified.json',out)
    return out
