"""Feed a bounded Phase 3 train split to the ordinary connected teaching loop.

Acquisition resumes from individual receipts. Each model call uses a new conversation.
Review wait is measured separately from the foreground answer and includes scheduling.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from time import monotonic, sleep

from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_connected_teacher import teacher_configuration
from moc_conversation import InventoryConversation
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle

def read(path):
    return json.loads(path.read_bytes())

def wait_for_job(journal, job_id, seconds):
    path = journal / "done" / (job_id + ".json")
    unanswered = journal / "unanswered" / (job_id + ".json")
    deadline = monotonic() + seconds
    while not path.is_file():
        if unanswered.is_file():
            return read(unanswered)
        require_headroom()
        if monotonic() >= deadline:
            raise RuntimeError(f"Review {job_id} remains pending. Rerun this command to resume from its receipt.")
        sleep(.2)
    return read(path)

def followups(folder, teacher_ids):
    records = []
    for path in folder.glob("*.json"):
        try:
            row = read(path)
        except FileNotFoundError:
            continue  # A completed worker moves its pending receipt.
        if row.get("kind") != "request" and row.get("teacher_id") in teacher_ids:
            records.append(row)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="Train split produced by export-phase3-batch.py")
    parser.add_argument("out", type=Path)
    parser.add_argument("--review-timeout", type=int, default=300)
    args = parser.parse_args()
    if os.getenv("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        parser.error("Use scripts/with-training-ram.py to keep the physical RAM reserve active.")
    payload = args.batch.read_bytes()
    batch = json.loads(payload)
    if (batch.get("split") != "train" or batch.get("eligible_for_training") is not True
            or batch.get("schema") != "anpm.external-stimuli.v1"):
        parser.error("Acquisition requires an exported training partition.")
    rows = batch["examples"]
    if not rows or len({r["id"] for r in rows}) != len(rows):
        parser.error("An acquisition batch must contain distinct source IDs.")
    root = Path(os.getenv("ANPM_CHECKPOINT_DIR",Path(os.getenv("XDG_STATE_HOME",Path.home()/".local/state"))/"anpm/pathways")).resolve()
    if cycle._policy(root)["mode"] != "on":
        parser.error("The automatic background worker must be on for this store.")
    args.out.mkdir(parents=True,exist_ok=True)
    manifest = {"batch_sha256":sha256(payload).hexdigest(),"store":str(root),"teacher":teacher_configuration(),
                "training_start":batch["offset"]+1,"count":len(rows)}
    path = args.out / "manifest.json"
    with cycle._lock(args.out / "acquisition.lock",blocking=False) as exclusive:
        if not exclusive:
            parser.error("Another process is already acquiring this batch.")
        if path.exists() and read(path)!=manifest:
            parser.error("The inputs, store or teacher differ from the existing run.")
        if not path.exists():
            save_report(path,manifest)
        store = ram_admission_store(root)
        journal = root / cycle.FOLDER
        cycle.resume(root)
        results = []
        for ordinal,item in enumerate(rows,batch["offset"]+1):
            require_headroom()
            path = args.out / f"row-{ordinal}.json"
            if path.exists():
                row = read(path)
                if row["source_id"] != item["id"] or row["prompt"] != item["prompt"]:
                    raise ValueError("A stored answer does not belong to this row.")
            else:
                tic = monotonic()
                r = ask_moc(item["prompt"],grounded=True,admissions_path=store,
                            conversation=InventoryConversation(),save=False)
                duration = (monotonic()-tic)*1000
                first = r.get("native") or {}
                row = dict(ordinal=ordinal,source_id=item["id"],source=item["source_component"],prompt=item["prompt"],
                           id=r.get("id"),answer=r.get("answer"),route=r["route"],variant=r.get("variant"),
                           answer_ms=duration,returned_utc=datetime.now(timezone.utc).isoformat(),
                           finish=first.get("finish_reason"),admission=r.get("admission"),reason=r.get("reason"),
                           prompt_rows=r.get("prompt_rows"),decode_rows=r.get("decode_rows"),
                           native_request=first.get("id"),foreground_teacher_calls=r.get("foreground_teacher_calls"),
                           router_feedback=r.get("router_feedback"))
                save_report(path,row)
            job = (row.get("router_feedback") or {}).get("id")
            if job and "review" not in row:
                review = wait_for_job(journal,job,args.review_timeout)
                row["review"] = review
                end = datetime.fromisoformat(row["returned_utc"]).timestamp()
                completed = review.get("updated_at", review.get("created_at"))
                row["review_wait_ms"] = max(0.0, (completed - end) * 1000)
                save_report(path,row)
            results.append(row)
            print(ordinal,row["route"],row.get("finish"),(row.get("review") or {}).get("decision"),flush=True)
        ids = {r["native_request"] for r in results if r.get("native_request")}
        deadline = monotonic() + args.review_timeout
        while followups(journal/"pending",ids):
            require_headroom()
            if monotonic() >= deadline:
                raise RuntimeError("A follow-up review remains pending. Rerun to resume.")
            sleep(.25)
        secondary = followups(journal/"done",ids)
        save_report(args.out/"results.json",dict(manifest=manifest,rows=results,policy=cycle._policy(root),
                    followups=secondary, finished_utc=datetime.now(timezone.utc).isoformat()))


if __name__ == "__main__":
    main()
