"""Run unlabelled, formerly held-out misses against the nominated reader."""
import json, shutil, time, os
from pathlib import Path
from moc_admission import ram_admission_store
from moc_role_teacher import directory
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_router_cycle import _save, _teacher_data, FOLDER
from moc_ram_guard import require_headroom

assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
D = Path(__file__).resolve().parent
C = Path.home() / ".cache/anpm/study/2026-12-14-text-relations"
S = C/"coach"
if not S.exists():
    shutil.copytree(C/"nominate-first",S,ignore=shutil.ignore_patterns(FOLDER))
os.environ.update(ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off")
store=ram_admission_store(S)
for pid, prompt in json.loads((D.parent/"evaluation/first/coaching-inputs.json").read_bytes()).items():
    require_headroom()
    f = directory(store,prompt)
    receipt=D/(pid+'.json')
    if not receipt.exists():
        start=time.perf_counter_ns()
        a=ask_moc(prompt,admissions_path=store,grounded=True,save=False,conversation=InventoryConversation())
        _save(receipt,dict(wall_ms=(time.perf_counter_ns()-start)/1e6,source=a))
    run=json.loads(receipt.read_bytes())["source"]
    print(pid,run["route"],run["answer"],run.get("router_feedback"),flush=True)
    if run.get("native"):
        f.mkdir(parents=True,exist_ok=True)
        _save(f/"input.json",dict(_teacher_data(run["native"]),prompt=prompt))
