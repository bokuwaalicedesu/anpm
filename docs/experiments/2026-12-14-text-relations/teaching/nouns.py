import os, json
from pathlib import Path
from moc_admission import ram_admission_store
from moc_role_teacher import directory, propose, labels

D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
assert os.environ.get("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
store = ram_admission_store(C / "evidence")
for label, prompt in json.loads((D / "inputs.json").read_text()).items():
    folder = directory(store, prompt)
    uid, rel = propose(folder, prompt)
    print(label, labels(folder, prompt, rel["other_question"]), flush=True)
