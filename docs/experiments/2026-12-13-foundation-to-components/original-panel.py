"""Reopen the six automatic courses and add the RAM primer to cover the original comparison."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import time
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_router_cycle import _journal, _save, resume
from moc_ram_guard import require_headroom

root=Path(__file__).resolve().parent
old=root.parent/"2026-12-13-concept-first-studies"
spec=importlib.util.spec_from_file_location("old_panel",old/"combined-study.py")
scorer=importlib.util.module_from_spec(spec)
spec.loader.exec_module(scorer)
def wait_worker(store):
    folder=_journal(store)
    resume(store)
    deadline=time.monotonic()+480
    while time.monotonic()<deadline:
        require_headroom()
        if not any((folder/"pending").glob("*.json")):
            return
        time.sleep(.8)
    raise RuntimeError("Timed out waiting for the automatic teacher")

if __name__=="__main__":
    work=Path(sys.argv[1]).resolve()
    dest=root/"original-panel"
    dest.mkdir(exist_ok=True)
    mode=sys.argv[2]
    if mode=="prepare":
        shutil.copytree(root/"fresh"/"pathways",work)
    store=ram_admission_store(work)
    if mode=="prepare":
        require_headroom()
        r=ask_moc("What is RAM?", admissions_path=store, grounded=True, save=False, general_max_tokens=1400)
        _save(dest/"ram-primer.json",r)
        wait_worker(store)
    elif mode in ("before","after"):
        scoring=dest/mode
        scoring.mkdir(exist_ok=True)
        scorer.score(store,scoring)
    elif mode=="learn":
        prior=json.loads((dest/"before"/"scores.json").read_bytes())
        for i,row in enumerate(prior):
            if row["grade"]=="no local answer":
                require_headroom()
                r=ask_moc(row["prompt"], admissions_path=store, grounded=True, save=False, general_max_tokens=1400)
                _save(dest/f"learning-{i}.json",r)
        wait_worker(store)
