"""Foreground and ordinary asynchronous qualification in separate study copies."""

import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import time

from inkling import save_report
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle
from seed import CACHE, HERE


def read(f):
    return json.loads(f.read_bytes())


def root(mode):
    return CACHE if mode == "public" else CACHE.parent / ("induction-" + mode)


def main(mode):
    assert mode in ("public","cost","energy")
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    require_headroom()
    q = {
        "public": read(HERE.parent / "194-201/batch/row-194.json")["prompt"],
        "cost": "Eva saves 8 dollars per week and Dan saves 3 dollars per week. What is the absolute difference between their savings over 4 weeks?",
        "energy": "Unit A consumes 5 joules per cycle and unit B consumes 2 joules per cycle. What is their total energy consumption over 3 cycles?",
    }[mode]
    shadow = root(mode)
    dest = HERE / mode
    dest.mkdir(exist_ok=True)
    if not shadow.exists():
        assert mode != "public"
        shutil.copytree(CACHE, shadow)
    os.environ["ANPM_CHECKPOINT_DIR"] = str(shadow)
    receipt = dest / "answer.json"
    if not receipt.exists():
        tic = time.monotonic()
        run = ask_moc(q, admissions_path=RamAdmissions(shadow), grounded=True,
                      conversation=InventoryConversation(), save=False)
        elapsed = (time.monotonic() - tic) * 1000
        save_report(receipt, dict(
            answer=run["answer"], wall_ms=elapsed, route=run["route"], native=run["native"],
            feedback=run.get("router_feedback"), calls=run["foreground_teacher_calls"],
        ))
    first = read(receipt)
    feed = first["feedback"]
    assert feed["decision"] in ("queued", "duplicate")
    journal = shadow / cycle.FOLDER
    wait = runpy.run_path("scripts/run-phase3-batch.py")["wait_for_job"]
    review = wait(journal, feed["id"], 420)
    save_report(dest / "worker.json", review)
    print(mode, review["decision"], review["reason"], flush=True)
    deadline = time.monotonic() + 210
    while list((journal / "pending").glob("*.json")):
        require_headroom()
        assert time.monotonic() < deadline
        time.sleep(.2)
    others = []
    for path in (journal / "done").glob("*.json"):
        rec = read(path)
        if rec.get("teacher_id") == first["native"]["id"] and rec.get("id") != feed["id"]:
            others.append(rec)
    save_report(dest / "auxiliary.json", others)
    dest_evidence = dest / "evidence"
    for path in (shadow / "three-port-lessons.v1").glob("*/*/*.json"):
        rel = path.relative_to(shadow / "three-port-lessons.v1")
        if mode != "public" and (HERE / "public" / "evidence" / rel).exists():
            continue
        file = dest_evidence / rel
        file.parent.mkdir(exist_ok=True,parents=True)
        shutil.copy2(path, file)


if __name__ == "__main__":
    main(sys.argv[1])
