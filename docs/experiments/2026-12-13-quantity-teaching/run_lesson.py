"""Revisit the original stored teacher answer with the normal durable router worker."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
import moc_router_cycle as cycle

CACHE = Path.home()/".cache/anpm/study/phase3-quantity"
PERSONAL = Path.home()/".local/state/anpm/pathways"


def records(path):
    return {p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(path.glob("*.apm"))}


def main():
    args = ArgumentParser()
    args.add_argument("arm", choices=("candidate","personal"))
    args = args.parse_args()
    if os.getenv("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        raise RuntimeError("Use with-training-ram.py.")
    os.environ.update(ANPM_TEACHER_ADAPTER="native", ANPM_NATIVE_URL="http://127.0.0.1:18769",
                      ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off")
    path = PERSONAL if args.arm == "personal" else CACHE/"candidate-store"
    if not path.exists():
        shutil.copytree(CACHE/"before-store",path)
    dest = HERE/("lesson.json" if args.arm == "personal" else "candidate-lesson.json")
    if dest.exists():
        raise RuntimeError("Evidence already exists for this arm.")
    store = ram_admission_store(path)
    root = path/cycle.FOLDER
    with cycle._lock(root/"service.lock", blocking=False) as acquired:
        if not acquired:
            raise RuntimeError("Personal teaching worker is already active.")
        if cycle._pending(root):
            raise RuntimeError("There are other pending requests in this store.")
        before = records(path)
        started = perf_counter()
        work = cycle.revisit_quantity_reviews(path)["work_ids"]
        reports = []
        while cycle._pending(root):
            tic = perf_counter()
            block = cycle.drain(store)
            reports.append(dict(wall_ms=1000*(perf_counter()-tic), result=block))
            if block.get("failed") or block.get("decision") != "finished":
                raise RuntimeError(str(block))
        elapsed = 1000*(perf_counter()-started)
        after = records(path)
        docs = [json.loads((root/"done"/(key+".json")).read_text()) for key in work]
        evidence = dict(arm=args.arm, utc=datetime.now(timezone.utc).isoformat(), store=str(path), wall_ms=elapsed,
                        store_before=len(before),store_after=len(after),added=sorted(after.keys()-before.keys()),
                        removed=sorted(before.keys()-after.keys()),changed_prior=[k for k in before.keys() & after.keys() if before[k]!=after[k]],
                        reviewed=docs,drains=reports,legacy_teacher_calls_repeated=0)
        save_report(dest,evidence)
        print("Observations",len(work),"Decisions",[(v["decision"],v["reason"]) for v in docs],
              "New graphs", evidence["added"],"Elapsed ms",round(elapsed))
        if not docs or not any(v["decision"] in ("verified","admitted") for v in docs):
            sys.exit(2)

if __name__ == "__main__":
    main()
