"""Run the portable interface against an isolated, steadily growing ANPM; preserve evidence at each step."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter_ns

from grade import HERE, freeze
from moc_admission import ram_admission_store
from moc_goods_apps import identifier

ORIGINAL=HERE/"growing-store"
STATE=Path(os.environ.get("ANPM_EXPERIMENT_STORE",str(ORIGINAL))).resolve()
RESULTS=HERE/"runs"
CAPABILITIES={"inkling":("line_subtotal","from-native-line-subtotal"),"external":("exclusive_tax","from-external-exclusive-tax")}


def write(path,data,exclusive=True):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x" if exclusive else "w",encoding="utf8") as stream:
        json.dump(data,stream,indent=2,ensure_ascii=False)
        stream.write("\n")


def files(path):
    records={}
    for file in sorted(path.rglob("*")):
        if file.is_file():
            records[str(file.relative_to(path))]={"bytes":file.stat().st_size,"sha256":hashlib.sha256(file.read_bytes()).hexdigest()}
    return {"files":records,"durable_bytes":sum(r["bytes"] for r in records.values()),
            "apm_bytes":sum(r["bytes"] for k,r in records.items() if k.endswith(".apm"))}


def admitted_teaching():
    last="phi-format" if (HERE/"reverse/phi-format.json").is_file() else "phi"
    reversed_paths=[HERE/"reverse"/(name+".json") for name in ("inkling",last)]
    if all(p.is_file() for p in reversed_paths):
        rows=[json.loads(p.read_bytes()) for p in reversed_paths]
        if all(row["api_return"]["status"]=="admitted" for row in rows): return rows
    receipts = [json.loads(path.read_bytes()) for path in sorted(RESULTS.glob("from-*.json")) if not path.stem.endswith("-before")]
    by_capability = {x["api_return"].get("capability"):x for x in receipts if x["api_return"].get("status")=="admitted"}
    return [by_capability[c] for c in ("line_subtotal","exclusive_tax")]


def acquisition_costs():
    rows=[]
    for path in sorted(RESULTS.glob("from-*.json")):
        if path.stem.endswith("-before"): continue
        run=json.loads(path.read_bytes())
        event=run["api_return"]
        where=Path(run.get("teaching_store",ORIGINAL))
        observation=json.loads((where/"portable-teaching-v1"/"jobs"/event["lesson_id"]/"observation.json").read_bytes())
        rows.append(dict(id=event["lesson_id"],capability=event["capability"],decision=event["status"],
                         reason=event.get("reason"),model=event["teacher_identity"]["model"],
                         usage=observation["receipt"]["usage"],teaching_ms=run["teaching_ms"],
                         proposal=observation["proposal"]))
    for who in ("inkling","phi","phi-format"):
        file=HERE/"reverse"/(who+".json")
        if not file.exists():continue
        run=json.loads(file.read_bytes())
        where=Path(run["teaching_store"])/"portable-teaching-v1/jobs"
        for attempt in run["training"]["attempts"]:
            obs=json.loads((where/attempt["lesson_id"]/"observation.json").read_bytes())
            rows.append(dict(id=attempt["lesson_id"],capability=attempt["capability"],decision=attempt["status"],reason=attempt.get("reason"),
                     model=attempt["teacher_identity"]["model"],usage=obs["receipt"]["usage"],
                     teaching_ms=obs["receipt"]["elapsed_ms"],timing="Provider call, see reverse summary for entire curriculum wall time",
                     proposal=obs["proposal"],assignment="reverse"))
    return rows


def score(arm,store,dest=None):
    env={**os.environ,"ANPM_EVALUATOR_HOST_NET":os.readlink("/proc/self/ns/net"),"ANPM_ROUTER_TEACHING":"off","ANPM_AUTO_SLEEP":"off","ANPM_TEACHER_ADAPTER":"disconnected"}
    return subprocess.run(["unshare","-Urn","--",sys.executable,"-B",str(HERE/"grade.py"),arm,str(store),
                           str(dest or RESULTS/(arm+".json"))],env=env,check=True)


def train(who,lesson_id=None,revise=None):
    from moc_portable_teaching import describe,get_result,teach
    name,normal_id=CAPABILITIES[who]
    key=lesson_id or normal_id
    if who=="inkling":
        if os.getenv("ANPM_TEACHER_ADAPTER") not in (None,"","native"):
            raise RuntimeError("First lesson must use the native Inkling observer")
    elif os.environ.get("ANPM_TEACHER_ADAPTER")!="http" or not os.environ.get("ANPM_TEACHER_MODEL"):
        raise RuntimeError("Second lesson requires a named external teacher through its real HTTP adapter")
    if who=="external" and "qwen" in os.environ["ANPM_TEACHER_MODEL"].casefold():
        raise ValueError("This teacher was excluded from further use by the study owner.")
    store=ram_admission_store(STATE)
    old=files(STATE)
    if who=="inkling" and old["apm_bytes"]:
        raise RuntimeError("First teacher must begin from an empty store")
    catalog=describe(store)
    memory_before=store.measure()
    write(RESULTS/(key+"-before.json"),{"catalog":catalog,"storage":old})
    begin=perf_counter_ns()
    result=teach(store,name,key,**({"revise":revise} if revise else {}))
    elapsed=(perf_counter_ns()-begin)/1e6
    fetched=get_result(store,key)
    after=files(STATE)
    write(RESULTS/(key+".json"),{"api_return":result,"get_result":fetched,"teaching_ms":elapsed,"teaching_store":str(STATE),
                                 "storage_before":old,"storage_after":after,"memory_before":memory_before,"memory_after":store.measure(),"observed_utc":datetime.now(timezone.utc).isoformat()})
    print(who,result.get("status"),"elapsed ms",round(elapsed), "durable bytes",old["durable_bytes"],after["durable_bytes"],flush=True)
    if result.get("status")!="admitted": print(str(result)[:1200],flush=True)


def transfer():
    from moc_portable_teaching import export_store,import_store
    archive=HERE/"transfer"/"two-teachers.bundle"
    archive.parent.mkdir(exist_ok=True)
    if archive.exists(): raise ValueError("Preserve the immutable export")
    bundle=export_store(ram_admission_store(STATE),archive)
    dest=HERE/"transfer"/"reopened-anpm"
    restored=import_store(archive,dest)
    before,after=files(STATE),files(dest)
    selected={k:v for k,v in before["files"].items() if k.endswith(".apm")}
    assert len(selected)==2 and all(after["files"].get(k)==v for k,v in selected.items())
    write(HERE/"transfer"/"comparison.json",{"bundle":str(archive.name),"bundle_bytes":archive.stat().st_size,
          "sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),"before":before,"restored":after,
          "source_directory":str(STATE),"destination_directory":str(dest),"identical_pathways":selected})
    score("relocated",dest)
    for arm,kind in (("without-extend","math"),("without-levy","economics")):
        replica=HERE/"transfer"/arm
        shutil.copytree(dest,replica)
        graph=replica/(identifier(kind)+".apm")
        if not graph.is_file(): raise RuntimeError("Missing saved source graph: "+str(graph))
        graph.unlink()
        retained=files(replica)
        write(replica.parent/(arm+"-storage.json"),{"removed_file":graph.name,"storage":retained})
        score(arm,replica)


if __name__=="__main__":
    freeze()
    cli=argparse.ArgumentParser()
    cli.add_argument("stage",choices=("empty","inkling","external","only-Inkling","both","transfer"))
    cli.add_argument("--lesson-id")
    cli.add_argument("--revise",help="Use ordinary teacher feedback from this withheld lesson ID")
    args=cli.parse_args()
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off")
    if args.stage in CAPABILITIES: train(args.stage,args.lesson_id,args.revise)
    elif args.stage=="transfer": transfer()
    else:
        if args.stage=="empty":
            if STATE.exists(): raise ValueError("Evaluation must begin in a new empty store")
            STATE.mkdir()
            write(RESULTS/"initial-storage.json",files(STATE))
        score(args.stage,STATE)
