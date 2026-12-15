"""Exercise a manual inspection, a new teacher lesson and an automatic batch on two private stores."""
import json
import os
from hashlib import sha256
from pathlib import Path
import runpy
import sys
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_auto_sleep import activity, configure, request, resume, status, wait
from moc_ram import Packed, RamAdmissions
from moc_sleep_generation import head, source_identity

PREVIOUS = HERE.parent / "2026-12-12-direct-consolidation"
SEED = PREVIOUS / "serving-seed.tar.gz"
PHRASES = HERE.parent / "2026-12-12-fallback-phrases"

def seed(path):
    path.mkdir()
    with tarfile.open(SEED) as archive:
        archive.extractall(path, filter="data")

def completed(path):
    if not wait(path, timeout=90):
        raise RuntimeError(f"Sleep deadline exceeded: {status(path)}")
    current = status(path)
    report = json.loads(Path(current["last_result"]["receipt"]).read_bytes())
    return {"status":current, "cycle":report}

def main():
    os.environ.update(ANPM_AUTO_SLEEP="on", ANPM_SLEEP_GENERATIONS="off")
    run_case = runpy.run_path(str(PHRASES / "study.py"))["run_case"]
    with tempfile.TemporaryDirectory(prefix="anpm-real-sleep-") as root:
        path = Path(root) / "pathways"
        seed(path)
        before = source_identity(path)
        baseline_head = head(path)
        assert baseline_head["active"] is None
        configure(path, mode="manual")
        # A manual inspection can be requested with no new lesson, even during inference.
        with activity(path):
            request(path)
            time.sleep(0.6)
            held = status(path)
            assert held["phase"] == "foreground active" and held["completed_cycles"] == 0
        unchanged = completed(path)
        assert unchanged["cycle"]["source"] == before and unchanged["cycle"]["status"] == "retained"
        print("Manual baseline", unchanged["cycle"]["elapsed_ms"], flush=True)
        first = run_case(path, "other_first")
        assert first["row"]["correct"] and first["receipt"]["status"] == "admitted", first["row"]
        learned = status(path)
        assert learned["pending"] == 1 and learned["completed_cycles"] == 1, learned
        changed = run_case(path, "other_changed")
        assert changed["row"]["correct"] and changed["row"]["prompt_rows"] + changed["row"]["decode_rows"] == 0
        assert status(path)["pending"] == 1
        request(path)
        new_source = completed(path)
        assert new_source["cycle"]["source"] != before and new_source["cycle"]["status"] == "retained"
        assert head(path) == baseline_head
        print("Teacher and transfer", first["row"]["grade"], changed["row"]["answer"], flush=True)

        # Replay two independently archived admissions using the same public durable API as learning.
        batch = Path(root) / "batch"
        seed(batch)
        originals = []
        for file in sorted(batch.glob("*.apm"))[:2]:
            originals.append((file.name, file.read_bytes(), Packed.read(file, bytes.fromhex(file.stem)).public()))
            file.unlink()
        configure(batch, mode="automatic", min_changes=2, idle_seconds=1.5)
        store = RamAdmissions(batch)
        states = []
        with activity(batch):
            for name, raw, row in originals:
                store.admit(row["contract"], row["program"], row["provenance"], graph=row.get("graph"))
                assert (batch / name).read_bytes() == raw
                states.append(status(batch))
            assert states[0]["pending"] == 1 and states[0]["phase"] == "waiting for changes"
            assert states[1]["pending"] == 2 and states[1]["phase"] == "foreground active"
        quiet = status(batch)
        assert quiet["phase"] == "waiting for idle", quiet
        automatic = completed(batch)
        assert automatic["status"]["completed_cycles"] == 1
        assert automatic["status"]["last_result"]["changes"] == 2
        assert automatic["cycle"]["head_after"] == baseline_head and source_identity(batch) == before
        result = dict(seed_sha256=sha256(SEED.read_bytes()).hexdigest(), python=sys.version,source_before=before,
                      baseline_foreground=held, manual_baseline=unchanged,teacher=first,after_teacher=learned,
                      transfer=changed,manual_after_learning=new_source, batch_admissions=[n for n,_,_ in originals],
                      threshold_states=states,idle=quiet,automatic_batch=automatic)
        (HERE/"results.json").write_text(json.dumps(result, indent=2) + "\n")
        print("Automatic batch", automatic["status"]["last_result"], flush=True)

if __name__ == "__main__":
    main()
