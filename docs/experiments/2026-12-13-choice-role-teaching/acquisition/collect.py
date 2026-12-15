"""Capture the six previously published misses via ordinary configured desktop inference."""
import json
import os
import sys
from pathlib import Path
from time import perf_counter
HERE=Path(__file__).resolve().parent
SCRIPTS=HERE.parents[3]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_ram_guard import require_headroom
from moc_router_cycle import _policy
if os.getenv("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
    raise SystemExit("Use with-training-ram.py")
store=ram_admission_store(Path.home()/".local/state/anpm/pathways")
if _policy(store)["mode"]!="on":
    raise SystemExit("Ordinary automatic teaching must be active")
panel=HERE.parents[1]/"2026-12-13-phase3-next-eight/prospective/counting-confirmation/panel.json"
for case in json.loads(panel.read_bytes())["rows"]:
    if case["group"]!="eligible":
        continue
    out=HERE/(case["id"]+"-foreground.json")
    if out.exists():
        continue
    require_headroom()
    start=perf_counter()
    row=ask_moc(case["prompt"],grounded=True,conversation=InventoryConversation(),admissions_path=store,save=False)
    save_report(out,{"prompt":case["prompt"],"wall_ms":(perf_counter()-start)*1000,"run":row})
    print(case["id"],row.get("answer"),row.get("router_feedback"),flush=True)
