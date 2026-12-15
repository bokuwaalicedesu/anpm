"""Focused source interventions after the separate word audits."""

from pathlib import Path
import os
import re
import json
from hashlib import sha256
from moc_ram import RamAdmissions
from moc_discrete_teacher import directory, identify, power_connectors, checked_inputs
from moc_router_cycle import _lock

D = Path(__file__).resolve().parent
ROOT = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed/integers"
assert str(os.getppid()) == os.environ.get("ANPM_RAM_SUPERVISOR_PID")
store = RamAdmissions(ROOT)
for n in (131, 145):
    native = json.loads(next(D.parent.glob(f"*/batch/row-{n}.json")).read_bytes())
    prompt = native["prompt"]
    folder = directory(store) / sha256(prompt.encode()).hexdigest()
    with _lock(folder / "learning.lock"):
        uid, plan = identify(folder, prompt)
        if plan["task"] == "power_digit":
            print("connectors", power_connectors(folder), flush=True)
        positions = [m.span() for m in re.finditer("[0-9]+", prompt)]
        print(n, checked_inputs(folder, prompt, plan["task"], positions), flush=True)
