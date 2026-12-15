import os, json
from pathlib import Path
from moc_admission import ram_admission_store
from moc_role_teacher import directory, collect, exam_events, exam_queries
from moc_router_cycle import _save

D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
assert os.environ.get("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
store = ram_admission_store(C / "evidence")
for label, prompt in json.loads((D / "inputs.json").read_text()).items():
    folder = directory(store, prompt)
    bank = collect(folder, prompt)
    events, readings = exam_events(folder, prompt, bank)
    print(label, events, flush=True)
    _save(
        D / (label + "-pilot.json"), dict(bank=bank, events=events, readings=readings)
    )
    try:
        r = exam_queries(folder, bank, events)
    except ValueError as e:
        print(e, flush=True)
        continue
    print(label, len(r), flush=True)
    _save(D / (label + "-pilot-queries.json"), r)
