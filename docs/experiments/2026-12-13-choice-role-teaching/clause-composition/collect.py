"""Request local clause rewrites and issue independent native checks."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_connected_teacher import request_teacher, valid_meter
from moc_choice_role_forms import number_spans
from moc_ram_guard import require_headroom

def schema(fields):
    return {"type":"object","properties":{k:{"type":v} for k,v in fields.items()},
            "required":list(fields),"additionalProperties":False}

def request(name,system,prompt,fields):
    path=HERE/(name+".json")
    messages=[{"role":"system","content":system},{"role":"user","content":prompt}]
    if path.exists():
        r=json.loads(path.read_bytes())
        if r['messages'] != messages: raise ValueError("Changed teacher protocol.")
        return r['reply']
    require_headroom()
    r=request_teacher(messages,max_tokens=384,response_schema=schema(fields))
    reply={k:r[k] for k in ("id","answer","structured","finish_reason","teacher_provider","teacher_adapter",
                            "elapsed_ms","prompt_rows","decode_rows") if k in r}
    save_report(path,{"messages":messages,"reply":reply})
    if r.get("finish_reason")!="eos" or not valid_meter(r):
        raise RuntimeError("Incomplete native response.")
    return reply

def substitute(text, c, s):
    nums=number_spans(text)
    if sorted(n['value'] for n in nums)!=[4,7]:
        raise ValueError("Source counts must each occur once and keep the original roles.")
    for n in reversed(nums):
        target = c if n['value']==7 else s
        text=text[:n['start']]+str(target)+text[n['end']:]
    return text

def main():
    if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()) or os.getenv("ANPM_TEACHER_ADAPTER")!="native":
        raise RuntimeError("A supervised native teacher is required.")
    source=json.loads((HERE.parents[1]/"2026-12-13-phase3-next-eight/prospective/batch/row-75.json").read_bytes())
    sentences=[s.strip() for s in re.split(r"(?<=[.?!])\s+",source["prompt"])]
    assert len(sentences)==3 and len(number_spans(sentences[0]))==2 and not number_spans(sentences[1])
    results=[]
    for i in range(2):
        old=sentences[i]
        r=request("rewrite-"+str(i), "Rewrite exactly one sentence with different wording for the same problem. Preserve ALL facts, the original actors and objects, every quantity and its role, and every rule. Keep it one complete sentence. Preserve originally stated numbers, and introduce no new numbers, clauses with exceptions, independent opinions, or pronouns with new referents.",
            json.dumps({"context":source["prompt"],"sentence_to_rewrite":old}),{"replacement":"string"})
        alt=r["structured"]["replacement"].strip()
        ok=12<=len(alt)<=350 and len(re.findall(r"[.?!](?=\s|$)",alt))<=1 and not alt.endswith('?') and alt.casefold()!=old.casefold()
        verdict=request("equivalence-"+str(i),"Assess the two statements in this context with the rest fixed. Do they say exactly the same substantive thing in BOTH directions, including the identities of entities and how they are related? Mark false if any constraint is newly added, missing, ambiguous or inverted. Rewording alone is fine.",
                        json.dumps({"context":source["prompt"],"original":old,"replacement":alt}),
                        {"same_facts":"boolean","same_referents":"boolean","same_constraints":"boolean","reason":"string"})
        checks=[]
        for c,s in ((3,2),(2,4)):
            tmp=sentences[:];tmp[i]=alt
            try: prompt=substitute(' '.join(tmp),c,s)
            except ValueError:
                ok=False
                break
            observed=request(f"probe-{i}-{c}-{s}","Compute the number the user requested. Record how many choices there are per position, the number of positions, and the number of possible outcomes.",
                             prompt,{"choices_per_position":"integer","positions":"integer","number_of_outcomes":"integer"})
            v=observed["structured"]
            correct=(v['choices_per_position'],v['positions'],v['number_of_outcomes'])==(c,s,c**s)
            checks.append({"question":prompt,"native_id":observed["id"],"correct":correct})
            ok=ok and correct
        verdict_ok=all(verdict["structured"][k] is True for k in ("same_facts","same_referents","same_constraints"))
        results.append({"slot":i,"original":old,"alternative":alt,"qualified":ok and verdict_ok,
                        "author_id":r["id"],"equivalence_id":verdict["id"],"numerical_checks":checks})
    save_report(HERE/"learning.json",{"source_id":source["native_request"],"sentences":sentences,"results":results})
    print([r["qualified"] for r in results],flush=True)
if __name__=="__main__":main()
