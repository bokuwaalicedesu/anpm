"""Save native lesson proofs, nominating an isolated reader from the original stream receipts."""

from hashlib import sha256
import os
import json
from pathlib import Path
from moc_ram import RamAdmissions
from moc_discrete_teacher import directory, identify, words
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
        if plan["task"] != "OTHER":
            vocab = words(folder, plan["task"], prompt)
            print(n, plan, vocab, flush=True)
