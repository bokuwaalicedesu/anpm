"""Submit ordinary requests on the growing ANPM and observe the default worker's durable decisions."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic, sleep

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle

def snapshot(path):
    router = path / cycle.FOLDER / "model.bin"
    bank = cycle.active_model(path)
    return dict(checkpoints={p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(path.glob("*.apm"))},
                router_bytes=router.stat().st_size if router.exists() else 0,
                router_sha256=sha256(router.read_bytes()).hexdigest() if router.exists() else None,
                generation=bank.get("generation"), rules=bank.get("rules", []))

def wait_for_receipt(path, work_id):
    started = monotonic()
    receipt = path / cycle.FOLDER / "done" / (work_id + ".json")
    while not receipt.is_file():
        require_headroom()
        if monotonic() - started > 240:
            raise RuntimeError(f"Worker has not completed {work_id}. Inspect the pending receipt before retry.")
        sleep(.2)
    return json.loads(receipt.read_bytes())

def main():
    if str(os.getppid()) != os.getenv("ANPM_RAM_SUPERVISOR_PID"):
        raise RuntimeError("Use with-training-ram.py.")
    os.environ.update(ANPM_TEACHER_ADAPTER="native", ANPM_NATIVE_URL="http://127.0.0.1:18769")
    for key in ("ANPM_ROUTER_TEACHING","ANPM_ROUTER_BATCH_SIZE","ANPM_ROUTER_MAX_WAIT_S","ANPM_CHECKPOINT_DIR"):
        os.environ.pop(key, None)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt")
    parser.add_argument("--state-home", type=Path)
    parser.add_argument("--case-id")
    args = parser.parse_args()
    if args.state_home:
        os.environ["XDG_STATE_HOME"] = str(args.state_home.resolve())
    path = Path(os.getenv("XDG_STATE_HOME",Path.home()/".local/state")) / "anpm/pathways"
    if cycle._policy(path)["mode"] != "on":
        raise RuntimeError("An ordinary personal store and automatic worker are required.")
    if not args.attempt.replace("-", "").isalnum():
        raise SystemExit("Pass a descriptive attempt name.")
    out = HERE / args.attempt
    out.mkdir(exist_ok=True)
    store = ram_admission_store(path)
    before = out / "start.json"
    if not before.exists():
        save_report(before, dict(utc=datetime.now(timezone.utc).isoformat(),policy=cycle._policy(path),
                                 state=snapshot(path)))
    sources = json.loads((HERE / "sources.json").read_bytes())
    if args.case_id:
        sources = [c for c in sources if c["id"] == args.case_id]
        if not sources:
            parser.error("Unknown experiment case")
    for case in sources:
        require_headroom()
        target = out / (case["id"] + ".json")
        if target.exists():
            row = json.loads(target.read_bytes())
        else:
            start = monotonic()
            run = ask_moc(case["prompt"], admissions_path=store, grounded=True, save=False,
                          conversation=InventoryConversation())
            returned = monotonic()
            keys = ("id","route","variant","answer","reason","admission","bindings","prompt_rows","decode_rows",
                    "foreground_teacher_calls","router_feedback","stages","contract_id","program")
            row = dict(case=case, response={k:run.get(k) for k in keys},
                       elapsed_ms=(returned-start)*1000,returned_utc=datetime.now(timezone.utc).isoformat())
            save_report(target, row)
        feedback = row["response"].get("router_feedback") or {}
        if feedback.get("id") and not row.get("review"):
            row["review"] = wait_for_receipt(path,feedback["id"])
            returned_at = datetime.fromisoformat(row["returned_utc"]).timestamp()
            row["ms_from_answer_to_review"] = (row["review"]["updated_at"] - returned_at) * 1000
            save_report(target, row)
        print(case["id"],row["response"]["route"],row["response"]["answer"],
              (row.get("review") or {}).get("decision"), (row.get("review") or {}).get("reason"),flush=True)
    save_report(out / "end.json",dict(utc=datetime.now(timezone.utc).isoformat(),state=snapshot(path)))

if __name__ == "__main__":
    main()
