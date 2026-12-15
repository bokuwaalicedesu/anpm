"""Collect the ordinary teacher fallback on a snapshot of the persistent ANPM."""

import os, shutil, time
from pathlib import Path
from moc_ram import RamAdmissions
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_router_cycle import _save, FOLDER
from moc_ram_guard import require_headroom

D = Path(__file__).resolve().parent
S = Path.home() / ".cache/anpm/study/2026-12-14-event-scope"
PERSONAL = Path.home() / ".local/state/anpm/pathways"
PROMPT = "Who won the race?\nIris finished first and Will came second."
if __name__ == "__main__":
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    target = S / "train"
    require_headroom()
    shutil.copytree(PERSONAL, target)
    os.environ.update(
        ANPM_CHECKPOINT_DIR=str(target),
        ANPM_ROUTER_TEACHING="manual",
        ANPM_AUTO_SLEEP="off",
    )
    start = time.perf_counter()
    run = ask_moc(
        PROMPT,
        admissions_path=RamAdmissions(target),
        conversation=InventoryConversation(),
        grounded=True,
        save=False,
    )
    feed = run["router_feedback"]
    _save(
        D / "source.json",
        dict(request=run, wall_ms=(time.perf_counter() - start) * 1000),
    )
    assert run["route"] == "inkling" and feed["decision"] == "queued"
    print(run["answer"], feed)
