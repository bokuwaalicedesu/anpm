"""Exercise the ordinary sleep scheduler on disposable copies of the frozen pathways."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
REF = HERE.parent / "2026-12-12-direct-consolidation"
sys.path.insert(0, str(ROOT / "scripts"))

import moc_auto_sleep as scheduler
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training
from moc_sleep_generation import benchmark_workspace, head, incumbent_image, source_identity, stage_benchmark


def persist(file, value):
    file.write_text(json.dumps(value, indent=2) + "\n")


def cycle(store, file):
    count = scheduler.status(store)["completed_cycles"]
    scheduler.request(store)
    if not scheduler.wait(store, timeout=60):
        raise RuntimeError(scheduler.status(store))
    done = scheduler.status(store)
    assert done["completed_cycles"] == count + 1, done
    receipt = json.loads(Path(done["last_result"]["receipt"]).read_bytes())
    persist(file, receipt)
    return receipt


def local_answer(store):
    prompt = " || ".join(json.loads((REF / "workload.json").read_bytes())[0])
    record = ask_moc(prompt, desktop_clock="2026-12-12T00:00:00+00:00", grounded=True,
                     admissions_path=RamAdmissions(store), save=False)
    assert record["route"] == "moc" and record["prompt_rows"] == record["decode_rows"] == 0
    return dict(route=record["route"], answer=record["answer"], positions=0,
                backend=record["context_trace"]["numeric_backend"])


def exercise(output, mode, cpu):
    output.mkdir(parents=True)
    archive = REF / "serving-seed.tar.gz"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != "9fb35de4c16ab8fdbe3232ac0cf82799265d37d9d34efc0d223f6dad5b4985fd":
        raise ValueError("Frozen archive changed")
    os.environ.update(ANPM_AUTO_SLEEP="on", ANPM_SLEEP_GENERATIONS="auto",
                      ANPM_SLEEP_QUALIFICATION_DIR=str(output / "evidence"))
    qualifier = runpy.run_path(str(ROOT / "scripts/qualify-sleep-deployment.py"))["qualify"]
    with benchmark_workspace() as temp, guarded_training() as guard:
        store = temp / "pathways"
        store.mkdir()
        with tarfile.open(archive) as source_files:
            source_files.extractall(store, filter="data")
        source = source_identity(store)
        before = incumbent_image(store, source, head(store))
        if mode == "active-flat":
            stage_benchmark(store, before, source=source, expected_head=head(store),
                            qualification=dict(fixture=True, source=source,
                                               arena_sha256=hashlib.sha256(before).hexdigest()))
        scheduler.configure(store, mode="manual", idle_seconds=0)
        answer = local_answer(store)
        first = cycle(store, output / "before-qualification.json")
        assert first["published"] is False
        directory = qualifier(store, output / "evidence", cpu, guard.check)
        decision = json.loads((directory / "decision.json").read_bytes())
        second = cycle(store, output / "after-qualification.json")
        assert second["published"] is decision["eligible"], second["reason"]
        after = incumbent_image(store, source, head(store))
        assert (len(after) < len(before)) == second["published"]
        again = cycle(store, output / "next-cycle.json")
        assert not again["published"] and again["head_after"] == second["head_after"]
        served = local_answer(store)
        assert source_identity(store) == source and served["answer"] == answer["answer"]
        persist(output / "outcome.json", dict(starting_mode=mode, source=source, before_bytes=len(before),
                after_bytes=len(after), before_answer=answer, after_answer=served, decision=second["reason"],
                published=second["published"], bundle=str(directory.relative_to(output))))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mode", choices=["growing", "active-flat"], required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cpu", type=int, default=2)
    args = cli.parse_args()
    exercise(args.output.resolve(), args.mode, args.cpu)
