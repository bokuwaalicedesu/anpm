"""One batch of local offline teacher nominations and a held-out shadow evaluation."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "research/scene-renderer")]
from moc_task_router import features
from path_native_client import ask, continue_visible_answer
import scene_binding
from scene_program import compile_scene, emit_scene, inspect_scene, material_meshes

def read(path):
    return json.loads((HERE / path).read_text())

def write(path,obj):
    with (HERE / path).open("x") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)
        f.write("\n")

def verify():
    for line in (HERE / "frozen.sha256").read_text().splitlines():
        want,filename=line.split()
        if hashlib.sha256((HERE / filename).read_bytes()).hexdigest()!=want:
            raise SystemExit(f"Frozen {filename} changed")

def nominate(filename):
    protocol=read("protocol.json")
    training=read("train.json")
    lines=[f"{i+1}. {q}" for i,(q,_) in enumerate(training)]
    rubric="\n".join(f"{k} = {v}" for k,v in protocol["orientation_labels"].items())
    prompt=("For each instruction classify what is required of the FIRST named object relative to the SECOND. "
            "Use the intended viewer's horizontal coordinates. Direction plus an extra distance, contact, "
            "size or other condition receives X. Ignore the named colors when classifying direction. "
            "Judge each line independently.\n"+rubric+"\nReturn exactly one line of choices in input order "
            "(letters separated by spaces).\n"+"\n".join(lines))
    # Fixed format allows any label sequence, and contains no target values.
    grammar='root ::= '+' " " '.join('[LRX]' for _ in training)
    with continue_visible_answer(prompt,"\n"):
        r=ask(prompt,mode="control",namespace="scene-relation-offline-pilot",save=False,pieces=False,
              max_tokens=768,output_grammar=grammar)
    if r["finish_reason"]!="eos" or r["route"]!="inkling":
        raise RuntimeError("Unexpected teacher run")
    labels=r["answer"].strip().split()
    if len(labels)!=len(training) or not set(labels)<={"L","R","X"}:
        raise ValueError("Malformed teacher reply")
    write(filename,{"sent_prompt":prompt,"grammar":grammar,"temperature":0,"seed":42,
          **{k:r.get(k) for k in ("id","created_at","route","finish_reason","answer","prompt_rows","decode_rows",
                                 "elapsed_ms","engine_timings","rendered_prompt")},"labels":labels})

def fixture():
    graph=compile_scene((HERE/"fixture.mjs").read_text())
    meshes=material_meshes(graph)
    d=inspect_scene(graph)
    cx = {n["inputs"][0]["ref"]: n["inputs"][1:] for n in d["nodes"] if n["primitive"]=="position.set"}
    camera=next(n for n in d["nodes"] if n["kind"]=="camera")
    # In this fixture the camera lies on +Z, faces the origin and has ordinary up; +X is screen-right.
    assert cx[camera["id"]]==[0,0,8] and any(n["primitive"]=="lookAt" and n["inputs"]==[{"ref":camera["id"]},0,0,0] for n in d["nodes"])
    assert sum(m["material_id"]==other["material_id"] for m in meshes for other in meshes)==len(meshes)==2
    assert all(cx[m["mesh_id"]][1:]==[0,0] for m in meshes)
    return graph,meshes,{m["mesh_id"]:cx[m["mesh_id"]][0] for m in meshes}

def split(prompt,meshes):
    # Deliberately narrow test grammar; reject all extra clauses and object roles.
    pattern=(r"(?:make|draw|render|show) (?:(?:a|an|the) )?([a-z]+) ([a-z]+) "
             r"([a-z -]+?) (?:(?:a|an|the) )?([a-z]+) ([a-z]+)\.?")
    m=re.fullmatch(pattern,prompt.strip().casefold())
    if not m:return None
    c1,n1,rel,c2,n2=m.groups()
    roles=[]
    for color,name in ((c1,n1),(c2,n2)):
        owners=[o for o in meshes if name in scene_binding._shape_words(o)]
        if color not in scene_binding.COLORS or len(owners)!=1:return None
        roles.append((owners[0],scene_binding.COLORS[color]))
    if roles[0][0]["mesh_id"]==roles[1][0]["mesh_id"]:return None
    return rel,roles

def guess(relation,bank):
    a=features(relation)
    by={}
    for phrase,label in bank.items():
        b=features(phrase)
        by[label]=max(by.get(label,0),len(a & b)/len(a | b))
    score=max(by.values(),default=0)
    best=[l for l,s in by.items() if s==score]
    return (best[0] if score>=0.24 and len(best)==1 else None),score

def trained(train_labels,meshes):
    bank={}
    rows=[]
    for (q,gold),observed in zip(read("train.json"),train_labels,strict=True):
        p=split(q,meshes)
        accepted=bool(p and gold==observed)
        if accepted:
            phrase=p[0]
            if bank.get(phrase,observed)!=observed:raise ValueError("Conflicting directional lesson")
            bank[phrase]=observed
        rows.append(dict(prompt=q,gold=gold,teacher=observed,admitted=accepted))
    return bank,rows

def candidate(prompt,meshes,x,bank,gate):
    parsed=split(prompt,meshes)
    if not parsed:return None,{"reason":"outside complete two-port syntax"}
    relation,roles=parsed
    direction,score=guess(relation,bank)
    details={"relation":relation,"label":direction,"similarity":score,"attested":relation in bank}
    if direction not in ("L","R"):return None,dict(details,reason="no directional nomination")
    if gate and bank.get(relation)!=direction:return None,dict(details,reason="unverified relationship")
    zero,one=[x[o["mesh_id"]] for o,_ in roles]
    if direction!=("L" if zero<one else "R"):return None,dict(details,reason="opposite spatial ordering")
    return {o["material_id"]:rgb for o,rgb in roles if o["color"]!=rgb},dict(details,reason="pass")

def evaluate(receipt,out):
    protocol=read("protocol.json")
    graph,meshes,x=fixture()
    desc=scene_binding.learn(protocol["fixture_prompt"],meshes)
    assert desc is not None
    bank,training=trained(read(receipt)["labels"],meshes)
    # Fit has finished. This is the first read of held-out prompt/grade contents.
    heldout=read("heldout.json")
    rows=[]
    metrics={arm:{"correct_bound":0,"miss_supported":0,"false_accept":0,"correct_defer":0,"wrong_bound":0}
             for arm in ("existing_binder","nominated_only","verified_rule")}
    role={m["material_id"]:m["geometry"].removesuffix("Geometry").lower() for m in meshes}
    for case,prompt,gold in heldout:
        row=dict(case=case,prompt=prompt,oracle=gold)
        for arm,tally in metrics.items():
            if arm=="existing_binder": value,trace=scene_binding.bind(prompt,desc),{}
            else:value,trace=candidate(prompt,meshes,x,bank,gate=arm=="verified_rule")
            actual=None
            if value is not None:
                # Exercise real typed IDs; emit down the same renderer input contract, with no rendering.
                emit_scene(graph,value)
                actual={role[m["material_id"]]:value.get(m["material_id"],m["color"]) for m in meshes}
            want={k:scene_binding.COLORS[v] for k,v in gold.items()} if gold else None
            status=("correct_defer" if actual is None else "false_accept") if want is None else (
                    "miss_supported" if actual is None else "correct_bound" if actual==want else "wrong_bound")
            tally[status]+=1
            row[arm]=dict(actual=actual,grade=status,**trace)
        rows.append(row)
    receipt_data=read(receipt)
    write(out,{"teacher_id":receipt_data["id"],"prompt_positions":receipt_data["prompt_rows"],
               "decode_positions":receipt_data["decode_rows"],"fixture_graph_bytes":len(graph),
               "frozen_files":(HERE/"frozen.sha256").read_text().splitlines(),"model":bank,
               "training":training,"metrics":metrics,"heldout":rows})
    print(json.dumps(metrics,indent=2))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["label","evaluate"])
    parser.add_argument("--receipt",default="teacher.json")
    parser.add_argument("--output",default="evaluation.json")
    args=parser.parse_args()
    verify()
    if args.mode=="label":nominate(args.receipt)
    else:evaluate(args.receipt,args.output)
