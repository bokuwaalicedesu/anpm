"""Collect the original foreground fallback and teacher-authored candidates in a fresh study store."""

import os, json
from pathlib import Path
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_role_teacher import directory, propose, author
from moc_router_cycle import _save, _teacher_data
from moc_ram_guard import require_headroom
from moc_conversation import InventoryConversation

D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
assert os.environ.get("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
os.environ.update(ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off")
store = ram_admission_store(C / "evidence")
for label, prompt in json.loads((D / "inputs.json").read_text()).items():
    folder = directory(store, prompt)
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "source.json"
    if not p.exists():
        require_headroom()
        result = ask_moc(
            prompt,
            conversation=InventoryConversation(),
            admissions_path=store,
            grounded=True,
            save=False,
        )
        print(result["route"], str(result.get("answer"))[:160], flush=True)
        assert (
            result["route"] == "inkling" and result["native"]["finish_reason"] == "eos"
        )
        _save(p, dict(source=result))
    node = json.loads(p.read_bytes())["source"]
    item = dict(_teacher_data(node["native"]), prompt=prompt)
    _save(folder / "input.json", item)
    _, rel = propose(folder, prompt)
    print(rel, flush=True)
    q, b = prompt.splitlines()
    print(author(folder, (q, rel["other_question"]), b), flush=True)
