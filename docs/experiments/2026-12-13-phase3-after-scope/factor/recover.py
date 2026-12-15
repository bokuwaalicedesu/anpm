"""Observe the default automatic worker revisiting the original completed Phase 3 T61 receipt."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic, sleep

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_admission import RamAdmissions
from moc_linear_factor import CONTRACT
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle


def load(path):
    return json.loads(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original",type=Path)
    parser.add_argument("--scalar", action="store_true")
    parser.add_argument("--choice-output", type=Path, help="Observe the repeated-choice worker and write the receipt here.")
    args=parser.parse_args()
    if os.getenv("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        parser.error("Use with-training-ram.py.")
    store=Path.home()/".local/state/anpm/pathways"
    run=load(args.original)
    job=run["router_feedback"]["id"]
    journal=store/cycle.FOLDER
    primary=load(journal/"done"/(job+".json"))
    if primary["decision"] != "withheld" or primary["teacher_id"] != run["native_request"]:
        raise RuntimeError("Expected an original withheld metered record")
    tic=monotonic()
    awakened=cycle.resume(store)
    version=cycle.SCALAR_REVIEW_VERSION if args.scalar else cycle.FACTOR_REVIEW_VERSION
    if args.choice_output:
        version=cycle.CHOICE_REVIEW_VERSION
    stamp=journal/(version+".json")
    while not stamp.is_file() and monotonic()-tic<360:
        require_headroom()
        sleep(.2)
    ids=load(stamp)["work_ids"]
    if not ids:
        raise RuntimeError("No archived completed lesson was offered to the new verifier")
    candidates=[journal/"done"/(id+".json") for id in ids]
    def finished():
        return next((load(p) for p in candidates if p.is_file() and (load(p).get("review_of")==job or (args.scalar and load(p).get("prompt")==run["prompt"]))),None)
    result=finished()
    while not result and monotonic()-tic<360:
        require_headroom()
        sleep(.2)
        result=finished()
    if result and args.scalar and result.get("review_of") != job:
        job=result["review_of"]
        primary=load(journal/"done"/(job+".json"))
    if not result or result.get("teacher_id")!=primary["teacher_id"]:
        raise RuntimeError("The original foreground receipt was not recovered")
    from moc_scalar_relation import CONTRACT as scalar_contract
    from moc_repeated_choices import CONTRACT as choice_contract
    lookup_contract = choice_contract if args.choice_output else scalar_contract if args.scalar else CONTRACT
    rec=RamAdmissions(store).lookup(lookup_contract)
    data={"utc":datetime.now(timezone.utc).isoformat(),"source":str(args.original),"primary_job":job,
          "primary_request_id":primary["teacher_id"],"original_decision":primary["decision"],"original_reason":primary["reason"],
          "primary_answer_digest":sha256(primary["teacher_answer"].encode()).hexdigest(),
          "normal_worker_woke":awakened,"wait_to_read_ms":(monotonic()-tic)*1000,
          "review":result,"new_record":rec,"reused_answer":result["teacher_answer"]==primary["teacher_answer"]}
    output = args.choice_output or (HERE.parent/"scalar-recovery.json" if args.scalar else HERE/"recovery.json")
    save_report(output,data)
    print(result.get("decision"),result.get("reason"),result["teacher_id"],"observations",len(result.get("probes",[])))
    if not rec or result["decision"] not in ("verified","admitted"):
        sys.exit(1)


if __name__=="__main__":
    main()
