"""Acquire a reverse numerical graph and qualify typed cross-root exports under changed inputs."""
import argparse
from fractions import Fraction
import json
from pathlib import Path

from moc_admission import ram_admission_store
from importlib import import_module
from moc_grounded_dendrites import SCHEMA as OBSERVATION
from moc_dendrite_training import discover
import moc_grounded as grounded
from moc_grounded_compiler import propose
from moc_grounded_vision import read_ocr
from moc_client import native_control
from moc_oven_composition import reference
from moc_temperature import oracle
from path_native_client import ask, DEFAULT_URL
from moc_ram_guard import require_headroom


def save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")


def observations(image):
    return {"attachment":image.name,"OCR from the attached PNG":[
        {"text":l.text,"bounds":[l.left,l.top,l.right,l.bottom]} for l in read_ocr(image)]}


def reverse_graph(store, out, endpoint):
    prompt = "Convert 392 °F to Celsius and show your work."
    b = grounded.bind(prompt)
    teacher_file = out/"reverse-answer.json"
    teacher = json.loads(teacher_file.read_text()) if teacher_file.is_file() else ask(prompt, mode="control",namespace="oven-conversion-training",save=False,pieces=False,
                  base_url=endpoint,max_tokens=2048,messages=[
                      {"role":"system","content":"Answer with two equation lines. The first states the numeric temperature equality with units in C or F. The second states the symbolic conversion formula using ASCII operators and variables C, F. No other text."},
                      {"role":"user","content":prompt}])
    save(out/"reverse-answer.json",teacher)
    require_headroom()
    graph,raw = propose(b,teacher["answer"],endpoint,max_tokens=2048)
    save(out/"reverse-proposal.json",raw)
    def check(candidate):
        for x in ["-40","32","98.6","212","377"]:
            _, values=grounded.evaluate(graph,{**b,"number":x},{})
            result=values[graph["nodes"][graph["output"]]["inputs"][1]]
            if result != oracle("F",Fraction(x)):
                return False
        return True
    verdict=grounded.learn(store,b,teacher["answer"],verified=teacher["route"]=="inkling" and teacher["prompt_rows"]>0,
                           proposed_graph=graph,validate_candidate=check)
    save(out/"reverse-admission.json",verdict)
    if not verdict["admitted"]:
        raise ValueError(verdict["reason"])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--endpoint",default=DEFAULT_URL)
    ap.add_argument("--lessons",type=Path,help="Trusted development manifest with adjacent assets/ PNGs")
    args=ap.parse_args()
    out=args.out
    store=ram_admission_store(args.store)
    require_headroom()
    if not store.lookup(reference("F")[2]):
        reverse_graph(store,out,args.endpoint)
    manifest = args.lessons or out/"development.json"
    events=[]
    helper=import_module("teach-grounded-dendrites")
    (out/"teacher").mkdir(exist_ok=True)
    for case in json.loads(manifest.read_text()):
        require_headroom()
        image=manifest.parent/"assets"/(case["id"]+".png")
        destination=out/"teacher"/(case["id"]+".json")
        if destination.exists():
            teacher=json.loads(destination.read_text())
        else:
            teacher=native_control(case["prompt"],"2026-12-07T00:00:00+00:00",
                                   grounded_evidence=helper.evidence(image),max_tokens=2048)
            save(destination,teacher)
        verdict=discover(store,{"schema":OBSERVATION,"image":image,"truth":case["truth"],
                                "prompt":case["prompt"],"teacher":teacher})
        events.append({"observation":case["id"],**verdict["grounded"]})
    save(out/"oven-link-discovery.json",events)



if __name__=="__main__":
    main()
