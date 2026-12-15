"""Restore the first two learned receipt components. The ordinary third admission wakes sleep."""
from pathlib import Path
import json
import os
import shutil
import sys
import tempfile
import time
from moc_goods_apps import context, identifier
from moc_ram import RamAdmissions, Packed, evidence_fields
from moc_teaching_loop import _where
import moc_auto_sleep as sleep

source = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
with tempfile.TemporaryDirectory(prefix="anpm-auto-components-") as tmp:
    path = Path(tmp)
    os.environ["ANPM_CHECKPOINT_DIR"] = tmp
    os.environ.pop("ANPM_AUTO_SLEEP", None)
    for kind in ("math", "economics", "python"):
        key = identifier(kind)
        old = source / (key + ".apm")
        _, before = _where(source, "goods_app_component", key)
        _, here = _where(path, "goods_app_component", key)
        here.mkdir(parents=True)
        shutil.copyfile(before / "index.bin", here / "index.bin")
        if kind != "python":
            shutil.copyfile(old, path / old.name)
    sleep.configure(path, mode="automatic", min_changes=1, idle_seconds=0.5)
    store = RamAdmissions(path)
    original = Packed.read(old, bytes.fromhex(key))
    store.admit(context("python"), json.loads(original.program), evidence_fields(original.provenance))
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        info = sleep.status(path)
        if info["completed_cycles"] or info.get("last_error"):
            break
        time.sleep(0.25)
    decision = info.get("last_result") or {}
    assert decision.get("trigger") == "automatic", info
    component = decision["component_consolidation"]
    assert len(component["candidates"]) == 4
    assert all(row["passed"] for row in component["candidates"])
    sleep.resume(path)
    time.sleep(1.5)
    quiet = sleep.status(path)
    assert quiet["pending"] == 0 and quiet["completed_cycles"] == 1, quiet
    evidence = json.loads(Path(decision["receipt"]).read_bytes())
    out.write_text(json.dumps(dict(trigger="automatic", prior_components=2, admitted="Python CLI",
        change_count=decision["changes"], cycle_count=quiet["completed_cycles"],
        pending_after_reconciliation=quiet["pending"], decision=evidence), indent=2)+"\n")
    print(decision["trigger"], component["selected"], quiet["pending"])
