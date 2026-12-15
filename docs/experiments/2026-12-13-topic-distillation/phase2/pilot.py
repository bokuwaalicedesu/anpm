"""Acquire a bounded curriculum on the native teacher, with source-grounded publication in an isolated store."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from time import perf_counter

SOURCE = Path(__file__).resolve().parent
HERE = Path(os.environ.get("ANPM_TOPIC_PILOT_RUN", SOURCE)).resolve()
if HERE != SOURCE:
    HERE.mkdir(parents=True, exist_ok=True)
    for entry in ("protocol.json", "protocol.sha256", "repair-protocol.json", "repair-protocol.sha256"):
        target = HERE / entry
        if not target.exists():
            shutil.copy2(SOURCE / entry, target)
        if target.read_bytes() != (SOURCE / entry).read_bytes():
            raise ValueError("The study's preregistered protocol differs in the supplied run directory")
PREVIOUS = SOURCE.parents[1] / "2026-12-13-example-induction"
sys.path.insert(0, str(PREVIOUS))
from acquire import api, serving
from moc_connected_teacher import request_teacher, teacher_configuration
from moc_ram_guard import guarded_training

PROTOCOL = json.loads((HERE / "protocol.json").read_bytes())
STORE = HERE / "pilot-store"
LESSON_ID = "inkling-topic-kelvo-initial"
TEXT = {"type": "string"}
INT = {"type": "integer"}


def shape(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def save(path, obj):
    with path.open("x") as stream:
        json.dump(obj, stream, indent=2)
        stream.write("\n")


def ask(name, prompt, schema):
    assert teacher_configuration()["adapter"] == "native"
    with guarded_training() as guard:
        memory = guard.check()
        start = perf_counter()
        row = request_teacher([{"role": "user", "content": prompt}], max_tokens=760, response_schema=schema)
        guard.check()
    save(HERE / (name + ".json"), {"prompt": prompt, "schema": schema, "native": row,
         "available_before": memory, "wall_ms": (perf_counter()-start)*1000})
    return row["structured"]


def propose():
    pattern = shape(family=TEXT, ordinary=TEXT, contrast=TEXT)
    rules = ("Brainstorm a curriculum around unit pricing. Give four genuinely distinct problem families. For each supply a short concrete example and a minimally changed wording that changes the operation or the price basis. "
             "Also teach a concise source lesson describing exactly these shop facts in your own words. Use only two sentences for this source, preserving the singular and plural names, the item count per package, the positive once-per-order extra, and the charge for every washer. "
             "Avoid adding unrelated numbers, discounts, or free items. Facts: " + PROTOCOL["source_facts"])
    ask("proposals", rules, shape(family_1=pattern, family_2=pattern, family_3=pattern, family_4=pattern, source_lesson=TEXT))


def train():
    proposal = json.loads((HERE / "proposals.json").read_bytes())["native"]["structured"]["source_lesson"]
    challenge = ("Use these shop facts: " + PROTOCOL["source_facts"] +
        " For 6 packages at 23 cents and 15 packages at 41 cents, give the delivered washer count, total cents when priced per washer, and total cents if the same numeric price is instead per package. Include the additional pieces once in each separate order.")
    expected = {}
    for i, pair in enumerate(PROTOCOL["challenge_scenarios"],1):
        n,price=pair["n"],pair["price_cents"]
        expected.update({f"count_{i}":5*n+2,f"per_washer_{i}":(5*n+2)*price,f"per_package_{i}":n*price})
    result = ask("contrast",challenge,shape(**{key:INT for key in expected}))
    save(HERE/"contrast-grade.json",dict(expected=expected,actual=result,passed=(result==expected)))
    if result!=expected:
        return
    shutil.copytree(PREVIOUS / "qualification-store", STORE, dirs_exist_ok=True)
    start=perf_counter()
    with serving(STORE,True) as base:
        result=api(base,"/discover",dict(lesson_id=LESSON_ID,lesson=proposal))
        assert api(base,"/lessons/"+LESSON_ID)==result
    save(HERE/"acquisition.json",dict(proposed_source=proposal,result=result,wall_ms=(perf_counter()-start)*1000))


if __name__=="__main__":
    os.environ["ANPM_TEACHER_ADAPTER"]="native"
    os.environ["ANPM_NATIVE_URL"]="http://127.0.0.1:18769"
    c=argparse.ArgumentParser()
    c.add_argument("mode",choices=["propose","train"])
    args=c.parse_args()
    if args.mode=="propose":
        propose()
    else:
        train()
