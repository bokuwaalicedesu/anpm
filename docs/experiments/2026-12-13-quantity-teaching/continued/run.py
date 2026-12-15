"""Run one foreground request then drain its real learning queue before the next."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]/"scripts"))
import moc_router_cycle as cycle
from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_ram_guard import require_headroom

PERSONAL = Path.home()/".local/state/anpm/pathways"
BATCH = Path.home()/".local/share/anpm/corpora/phase3-v1/batches/training-00041-00048.json"


def main():
    if os.getenv("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        raise RuntimeError("The acquisition needs the physical RAM supervisor.")
    os.environ.update(ANPM_TEACHER_ADAPTER="native", ANPM_NATIVE_URL="http://127.0.0.1:18769",
                      ANPM_ROUTER_TEACHING="manual", ANPM_ROUTER_BATCH_SIZE="1", ANPM_AUTO_SLEEP="off")
    hashes = [line.split()[0] for line in (HERE/"freeze.sha256").read_text().splitlines()]
    if [sha256(path.read_bytes()).hexdigest() for path in (HERE/"panel.json", BATCH)] != hashes:
        raise RuntimeError("The frozen source or fresh panel changed.")
    store = ram_admission_store(PERSONAL)
    journal = PERSONAL/cycle.FOLDER
    rows = []
    with cycle._lock(journal/"service.lock", blocking=False) as acquired:
        if not acquired:
            raise RuntimeError("The desktop teacher worker is active.")
        for ordinal,item in enumerate(json.loads(BATCH.read_bytes())["examples"],41):
            target = HERE/f"row-{ordinal}.json"
            if target.exists():
                rows.append(json.loads(target.read_bytes()))
                continue
            pending = HERE/f"answer-{ordinal}.json"
            if not pending.exists():
                if cycle._pending(journal):
                    raise RuntimeError("Unrelated router observations are pending.")
                require_headroom()
                tic = perf_counter()
                run = ask_moc(item["prompt"],grounded=True,conversation=InventoryConversation(), admissions_path=store, save=False)
                ms = (perf_counter()-tic)*1000
                primary = run.get("native") or {}
                row = {"ordinal":ordinal,"id":item["id"],"source":item["source_component"],"prompt":item["prompt"],
                       "route":run["route"],"answer":run.get("answer"), "answer_ms":ms,"admission":run.get("admission"),
                       "finish":primary.get("finish_reason"), "positions":[run.get("prompt_rows"),run.get("decode_rows")],
                       "primary_request_id":primary.get("id"),"feedback":run.get("router_feedback"),
                       "reason":run.get("reason"),"foreground_calls":run.get("foreground_teacher_calls",[])}
                save_report(pending,row)
            row = json.loads(pending.read_bytes())
            review_start = perf_counter()
            reports = []
            while cycle._pending(journal):
                require_headroom()
                report = cycle.drain(store)
                if report["decision"] != "finished" or report.get("failed"):
                    raise RuntimeError(str(report))
                reports.append(report)
            row.update(review_ms=(perf_counter()-review_start)*1000, reviews=reports)
            save_report(target,row)
            rows.append(row)
            print(ordinal,row["route"],row["finish"],round(row["answer_ms"]),flush=True)
    save_report(HERE/"results.json", {"utc":datetime.now(timezone.utc).isoformat(),"rows":rows,"window":1,
        "decisions":Counter(d["decision"] for r in rows for p in r["reviews"] for d in p["items"])})
if __name__ == "__main__":
    main()
