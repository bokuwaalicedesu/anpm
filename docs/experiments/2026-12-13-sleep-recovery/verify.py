"""Replay two real calendar admissions using a temporary copy and the automatic worker."""
import json
import os
from pathlib import Path
import shutil
import tempfile

from moc_auto_sleep import activity, configure, prepare, status, wait
from moc_ram import Packed, RamAdmissions

source = Path(os.environ.get("ANPM_CHECKPOINT_DIR", Path.home()/".local/state/anpm/pathways")).resolve()
records = []
for file in sorted(source.glob("*.apm")):
    record = Packed.read(file, bytes.fromhex(file.stem)).public()
    contract = record["contract"]
    if contract.get("domain") == "calendar" and "operation" not in contract and contract.get("reference") in {"today", "tomorrow"}:
        records.append((file.name, record))
assert {row["contract"]["reference"] for _, row in records} == {"today", "tomorrow"}
with tempfile.TemporaryDirectory(prefix="anpm-sleep-recovery-") as tmp:
    dest = Path(tmp)/"pathways"
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns("sleep-v1", *(name for name, _ in records)))
    # Enroll only this temporary copy. Its worker inherits this enrollment.
    os.environ["ANPM_CHECKPOINT_DIR"] = str(dest)
    prepare(dest)
    configure(dest, mode="automatic", min_changes=len(records), idle_seconds=.2)
    store = RamAdmissions(dest)
    with activity(dest):
        for _, row in records:
            store.admit(row["contract"], row["program"], row["provenance"], graph=row.get("graph"))
        queued=status(dest)
        assert queued["pending"]==len(records) and queued["completed_cycles"]==0 and queued["phase"]=="foreground active"
    assert wait(dest, timeout=30)
    end = status(dest)
    last=end["last_result"]
    assert end["pending"]==0 and end["completed_cycles"]==1 and not end["last_error"] and last["trigger"]=="automatic"
    assert last["changes"]==len(records) and last["teacher_positions"]==0
    for _, row in records:
        assert store.lookup_execution(row["contract"])["program"]==row["program"]
    receipt = json.loads(Path(last["receipt"]).read_bytes())
    assert all(c["equivalent"] and c["roots_verified"]==last["pathways"] for c in receipt["candidates"])
    print(json.dumps(dict(calendar_references=[r["contract"]["reference"] for _,r in records],
                          queued_phase=queued["phase"], pending_at_end=end["pending"], trigger=last["trigger"],
                          completed_cycles=end["completed_cycles"], processed=last["changes"],
                          receipt=receipt), indent=2))
