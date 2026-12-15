"""Replay archived ordinary teacher lessons against incrementally available graph records."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from moc_curriculum import write_durable
from moc_grounded_dendrites import archived_lesson
from moc_dendrite_training import discover
from moc_context_links import inventory
from moc_oven_composition import compose
from moc_ram import RamAdmissions


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--store",type=Path,required=True)
    ap.add_argument("--seed",type=Path,required=True)
    ap.add_argument("--report",type=Path)
    args=ap.parse_args()
    folder=args.out
    target=RamAdmissions(args.store)
    if target.records() or inventory(target.path)[0] or (target.path/"grounded-lessons").exists():
        raise ValueError("Use a new isolated output store for this training experiment")
    source=RamAdmissions(args.seed)
    rows=json.loads((folder/"development.json").read_text())
    record={"schema":"anpm.grounded-discovery-study.v1","input_sha256":sha256((folder/"development.json").read_bytes()).hexdigest(),"events":[]}
    def run(name,**params):
        start=perf_counter()
        result=discover(target,**params)
        record["events"].append({"event":name,"elapsed_ms":(perf_counter()-start)*1000,**result["grounded"]})
    # Accumulate actual native lessons even before relevant graph contracts become available.
    for row in rows[:2]:
        run("teacher lesson "+row["id"],lesson=archived_lesson(folder,row))
    for row in source.records():
        target.admit(row["contract"],row["program"],row["provenance"],graph=row.get("graph"))
        run("graph available "+row["contract"]["operation"],changed_contract=row["contract"])
    for row in rows[2:]:
        run("teacher lesson "+row["id"],lesson=archived_lesson(folder,row))
    target=RamAdmissions(target.path)
    run("restart with no new lessons")
    if len(inventory(target.path)[0])!=2 or len(record["events"][-1]["existing"])!=2:
        raise ValueError("Did not recover both expected compatible links")
    # End-to-end on changed images stored in the prior study; isolated from link induction.
    old=Path(__file__).resolve().parents[1]/"benchmarks/context-roots/oven-images"
    tests=[("c205.png","F","401"),("f356.png","C","180"),("missing-unit.png","F",None)]
    record["transfer"]=[]
    for filename,dst,expected in tests:
        outcome=compose(target,old/filename,dst)
        actual=outcome["trace"].get("result")
        record["transfer"].append({"file":filename,"target":dst,"expected":expected,"actual":actual,
                                   "passed":expected==actual,"trace":outcome["trace"],"reason":outcome["reason"]})
    receipt_dir=target.path/"grounded-lessons"
    record["evidence_bytes"]={k:sum(p.stat().st_size for p in (receipt_dir/k).glob("*")) for k in ("images","receipts")}
    record["teacher"]=[{"id":r["id"],**{k:archived_lesson(folder,r)["teacher"][k] for k in
                       ("answer","prompt_rows","decode_rows","elapsed_ms","finish_reason")}} for r in rows]
    write_durable(args.report or folder/"study.json",record)
    if not all(r["passed"] for r in record["transfer"]):
        raise SystemExit("Changed input transfer failed")


if __name__=="__main__":
    main()
