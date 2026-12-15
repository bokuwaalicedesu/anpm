"""Acquire short counting conditions from a pluggable teacher and check both sides in fresh calls."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2].parent/"scripts"))
from inkling import save_report
from moc_connected_teacher import request_teacher
from moc_ram_guard import require_headroom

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
        assert receipt["instruction"]==instruction and receipt["prompt"]==prompt and receipt["schema"]==schema
    else:
        require_headroom()
        answer=request_teacher([{"role":"system","content":instruction},{"role":"user","content":prompt}],
                               max_tokens=410,response_schema=schema)
        if answer.get("finish_reason")!="eos" or not answer.get("id"):
            raise ValueError(str(answer.get("finish_reason")))
        receipt=dict(instruction=instruction,prompt=prompt,schema=schema,native=answer)
        save_report(path,receipt)
    a=receipt["native"]
    return a["id"],json.loads(a["answer"])

def main():
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        raise SystemExit("Run via with-training-ram.py.")
    accepted=[]
    for guard,meaning in MEANING.items():
        folder=HERE/guard
        folder.mkdir(exist_ok=True)
        draft_schema=obj({k:obj({"yes":STRING,"no":STRING}) for k in KEYS})
        intro="You are a language teacher writing training data. Produce three pairs of natural short English clauses. No commentary. Use different verbs and nouns in each pair. Keep each clause under 13 words."
        design=f"Concept: {meaning} In each pair the yes clause must clearly affirm this concept; the no clause must clearly violate it. Use natural puzzle, music or drawing language. Make the two clauses differ as little as possible. Short meaningful phrases only, without quantities."
        author,data=call(folder,"author",intro,design,draft_schema)
        order=sorted(((k,v) for k in KEYS for v in ('yes','no')),key=lambda kv:sha256((guard+str(kv)).encode()).digest())
        tokens={f"r{i}":pair for i,pair in enumerate(order)}
        text={label:data[k][side] for label,(k,side) in tokens.items()}
        marks=obj({i:{"type":"string","enum":["affirms","denies","unclear"]} for i in tokens})
        first,judgment=call(folder,"reader","Read each isolated statement literally. Judge the specified property separately for each row. Unsupported, ambiguous or unrelated statements are unclear. Do not assume omitted conditions.",
                            meaning+"\n"+json.dumps(text),marks)
        reverse={f"s{i}":pair for i,pair in enumerate(reversed(order))}
        trial={i:data[k][side] for i,(k,side) in reverse.items()}
        verdict=obj({i:{"type":"string","enum":["preserved","changed","undecided"]} for i in trial})
        scen=("A baseline counts all four assignments AA, AB, BA and BB to two distinct occupied positions. "
              "Both labels are available at either position. Other properties are fixed. "
              "For each new statement, judge whether it explicitly preserves the selected property, changes it "
              "so the baseline no longer answers that question, or leaves it undecided.")
        second,check=call(folder,"counterfactual",scen,meaning+"\n"+json.dumps(trial),verdict)
        assert len({author,first,second})==3
        m={pair:judgment[label] for label,pair in tokens.items()}
        v={pair:check[label] for label,pair in reverse.items()}
        for k in KEYS:
            if (m[k,"yes"],m[k,"no"],v[k,"yes"],v[k,"no"])==("affirms","denies","preserved","changed"):
                accepted.append(dict(guard=guard,positive=data[k]["yes"],negative=data[k]["no"],
                                     teacher_id=author,verifier_id=first,counterfactual_id=second))
        save_report(HERE/"verified.json",accepted)
        print(guard,len([row for row in accepted if row['guard']==guard]),flush=True)

if __name__=="__main__":
    main()
