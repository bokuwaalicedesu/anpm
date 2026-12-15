"""Assemble the qualified clauses as typed alternatives and execute a held-back composition."""
from hashlib import sha256
from itertools import product, permutations
from pathlib import Path
import argparse
import json
import os
import re
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_choice_role_forms import _tokens, number_spans
from moc_context_links import contract_id
from moc_ram import RamAdmissions, encode
from moc_repeated_choices import CONTRACT, Dimensions, execute, graph

TAG_CHOICES = 128
TAG_POSITIONS = 129
FORMAT = "verified-choice-clauses.v1"


def parts(text):
    # Retain all characters except whitespace and the final sentence marker.
    # Periods within a word, number or abbreviation are left in the sentence.
    return [v for v in re.split(r"(?<=[.?!])\s+",text.strip()) if v]


def clause(text):
    question=text.endswith('?')
    text = text[:-1] if text.endswith(('.','?')) else text
    if not text or len(text)>800:
        raise ValueError("Invalid clause")
    # Prefix a structural sentinel so the common tokenization can encode clauses
    # without numerals. The sentinel is discarded before computing the signature.
    tokens=_tokens("0 "+text)
    if not tokens:
        raise ValueError("Unsupported cardinal or clause length")
    keys=[v.key for v in tokens[1:]]
    return sha256(encode([question,keys])).digest(), number_spans(text)


def anchor_contract(sentences):
    digest,_=clause(sentences[-1])
    return {"domain":"basic_math","operation":"choice_clause_family",
            "policy":"qualified-equivalent-clauses-v1","required_tail":digest.hex(),
            "clauses":len(sentences)}


def learn(study, source, store):
    if not all(r["qualified"] for r in study["results"]):
        return None
    original=study["sentences"]
    target=store.lookup_execution(CONTRACT)
    if not target or not target.get("numeric_qualified") or target.get("graph")!=graph():
        raise ValueError("Underlying graph absent or unqualified.")
    n=[x["value"] for x in number_spans(source['prompt'])]
    # The model's source contains one explicit grounded answer and unequal roles.
    from moc_repeated_choices import conclusion
    total=conclusion(source["answer"])
    aligned=[(c,s) for c,s in permutations(n,2) if 1<=c<=32 and 1<=s<=16 and c**s==total]
    if len(aligned)!=1:
        raise ValueError("Roles ambiguous in primary evidence")
    c,s=aligned[0]
    blob=bytearray([len(original)])
    for i,old in enumerate(original):
        alternatives=[old]+[r["alternative"] for r in study["results"] if r["slot"]==i]
        blob.append(len(alternatives))
        role_signature=None
        for text in alternatives:
            digest,nums=clause(text)
            tags=bytes(TAG_CHOICES if z["value"]==c else TAG_POSITIONS if z["value"]==s else z["value"] for z in nums)
            # A local replacement must consume and produce the same numerical ports.
            signature=sorted(tags)
            if role_signature is not None and role_signature!=signature:
                raise ValueError("Changed role or literal count inside a proposed alternative")
            role_signature=signature
            blob.extend(digest);blob.append(len(tags));blob.extend(tags)
    contract=anchor_contract(original)
    store.admit(contract,[FORMAT,blob.hex()],{"teacher_request_id":source["native_request"],
                "teaching":study,"proof":"Native bidirectional equivalence check and two independently solved interventions for each axis."})
    return {"contract":contract,"id":contract_id(contract),"encoded_bytes":len(blob)}


def run(prompt, store):
    t=perf_counter_ns()
    sentences=parts(prompt)
    if not 2<=len(sentences)<=12:
        return {"route":"deferred","reason":"Unexpected clause count."}
    try:
        data=[clause(sentence) for sentence in sentences]
    except ValueError:
        return {"route":"deferred","reason":"Invalid clause encoding."}
    row=store.lookup_execution(anchor_contract(sentences))
    if not row: return {"route":"deferred","reason":"No matching request anchor and arity."}
    program=row["program"]
    if len(program)!=2 or program[0]!=FORMAT:
        return {"route":"deferred","reason":"Unrecognized clause family."}
    payload=bytes.fromhex(program[1]); cursor=1
    roles={}; used=[]
    for i,(actual,spans) in enumerate(data):
        variants=payload[cursor];cursor+=1
        matched=[]
        for j in range(variants):
            key=payload[cursor:cursor+32];n=payload[cursor+32]
            tags=payload[cursor+33:cursor+33+n];cursor+=33+n
            if actual==key and n==len(spans):
                matched.append((j,tags))
        if len(matched)!=1:
            return {"route":"deferred","reason":"Required learned clause did not match.","clause":i}
        j,tags=matched[0]; bindings={}
        for tag,span in zip(tags,spans):
            if tag in (TAG_CHOICES,TAG_POSITIONS):
                port="choices" if tag==TAG_CHOICES else "slots"
                if port in roles and roles[port]!=span["value"]:
                    return {"route":"deferred","reason":"Conflicting port value."}
                roles[port]=span["value"];bindings[port]=span
            elif tag!=span["value"]:
                return {"route":"deferred","reason":"A fixed value changed."}
        used.append({"clause":i,"variant":j,"port_values":bindings})
    if roles.keys()!={"choices","slots"}:
        return {"route":"deferred","reason":"Unbound operand."}
    target=store.lookup_execution(CONTRACT)
    if not target or not target.get("numeric_qualified") or target.get("graph")!=graph():
        return {"route":"deferred","reason":"Missing numerical graph."}
    try: value=execute(target["graph"],Dimensions(**roles))
    except ValueError:
        return {"route":"deferred","reason":"Out of domain."}
    return {"route":"local","value":value,"clauses":used,"target":contract_id(CONTRACT),"elapsed_ms":(perf_counter_ns()-t)/1e6}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("store",type=Path)
    parser.add_argument("--retry", action="store_true")
    args=parser.parse_args()
    arm=HERE/"retry" if args.retry else HERE
    if socket.if_nameindex()!=[(1,"lo")] or os.readlink("/proc/self/ns/net")==os.getenv("PARENT_NET"):
        raise SystemExit("Use an isolated network namespace.")
    contacts=[]
    def audit(event,vals):
        if event=="socket.connect" and vals[0].family in (socket.AF_INET,socket.AF_INET6):
            contacts.append(str(vals[1]));raise RuntimeError("Teacher offline")
    sys.addaudithook(audit)
    evidence=json.loads((arm/"learning.json").read_text())
    source=json.loads((HERE.parents[1]/"2026-12-13-phase3-next-eight/prospective/batch/row-75.json").read_text())
    with TemporaryDirectory() as d:
        temp=shutil.copytree(args.store,Path(d)/"pathways")
        target=RamAdmissions(temp)
        before=len(list(temp.glob('*.apm')))
        admitted=learn(evidence,source,target)
        out={"store":str(args.store),"research_copy":True,"prior_paths":before,"admitted":admitted,"cases":[],"socket_attempts":contacts}
        if admitted:
            # Reopen the admission and numerical graph from the copied store.
            target=RamAdmissions(temp)
            sentences=evidence["sentences"][:]
            for row in evidence["results"]:
                sentences[row["slot"]]=row["alternative"]
            from collect import substitute
            prompt=substitute(" ".join(sentences),5,3)
            guard_cases=[("missing clause"," ".join(parts(prompt)[:1]+parts(prompt)[2:])),
                    ("additional restriction",prompt+" One of the positions is already fixed."),
                    ("reversal of order scope",prompt+" Ignore the order when counting."),
                    ("reversal of reuse",prompt+" Each alternative is available only once."),
                    ("different goal",prompt.replace(parts(prompt)[-1],"Which of the codes is most likely?"))]
            cases=[("unseen combination",prompt,True)]+[(key,txt,False) for key,txt in guard_cases]
            expected=sum(1 for _ in product(range(5),repeat=3))
            for key,txt,eligible in cases:
                result=run(txt,target)
                good=result.get("value")==expected and result["route"]=="local" if eligible else result["route"]=="deferred"
                out["cases"].append({"case":key,"prompt":txt,"expected":expected if eligible else "defer",
                                   "result":result,"correct":good})
            if not all(x["correct"] for x in out["cases"]):
                save_report(arm/"offline.json",out);raise ValueError("Clause evaluation failed")
        save_report(arm/"offline.json",out)
        print("qualified",bool(admitted),"cases",len(out["cases"]),"contacts",contacts)
if __name__=="__main__":main()
